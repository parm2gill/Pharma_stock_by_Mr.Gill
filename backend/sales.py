from datetime import date
from flask import Blueprint, request, jsonify
from backend.auth import login_required, admin_required
from backend.db import get_db

sales_bp = Blueprint("sales", __name__, url_prefix="/api")


def fefo_allocate(db, medicine_id, qty):
    """Allocate qty from batches ordered by expiry date (FEFO: first expiry, first out)."""
    batches = db.execute(
        "SELECT * FROM batches WHERE medicine_id=? AND quantity>0 "
        "AND (expiry_date IS NULL OR expiry_date >= date('now')) "
        "ORDER BY expiry_date IS NULL, expiry_date, id",
        (medicine_id,),
    ).fetchall()
    allocations = []
    remaining = qty
    for b in batches:
        if remaining <= 0:
            break
        take = min(b["quantity"], remaining)
        allocations.append({"batch": b, "take": take})
        remaining -= take
    return allocations, remaining


@sales_bp.route("/sales")
@login_required
def list_sales():
    rows = get_db().execute(
        "SELECT s.*, u.username FROM sales s "
        "LEFT JOIN users u ON u.id=s.user_id ORDER BY s.id DESC LIMIT 200"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@sales_bp.route("/sales/<int:sid>")
@login_required
def sale_detail(sid):
    db = get_db()
    s = db.execute("SELECT * FROM sales WHERE id=?", (sid,)).fetchone()
    if s is None:
        return jsonify({"error": "Not found"}), 404
    items = db.execute(
        "SELECT si.*, m.name as medicine_name, b.batch_ref, b.expiry_date "
        "FROM sale_items si JOIN medicines m ON m.id=si.medicine_id "
        "JOIN batches b ON b.id=si.batch_id WHERE si.sale_id=?",
        (sid,),
    ).fetchall()
    return jsonify({"sale": dict(s), "items": [dict(r) for r in items]})


@sales_bp.route("/sales", methods=["POST"])
@admin_required
def create_sale():
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if not items:
        return jsonify({"error": "No items in sale"}), 400
    db = get_db()
    sdate = data.get("sale_date") or date.today().isoformat()
    discount = float(data.get("discount") or 0)
    cur = db.execute(
        "INSERT INTO sales (sale_date, customer_name, discount, total, note, user_id) VALUES (?,?,?,?,?,?)",
        (
            sdate,
            data.get("customer_name"),
            discount,
            0,
            data.get("note"),
            request.headers.get("X-User-Id") or None,
        ),
    )
    sid = cur.lastrowid
    total = 0
    for it in items:
        mid = it.get("medicine_id")
        qty = float(it.get("quantity") or 0)
        if qty <= 0 or not mid:
            continue
        med = db.execute("SELECT * FROM medicines WHERE id=?", (mid,)).fetchone()
        if med is None:
            continue
        unit_price = float(it.get("unit_price") or med["price"] or 0)
        chosen_batch = it.get("batch_id")
        if chosen_batch:
            batch = db.execute(
                "SELECT * FROM batches WHERE id=? AND medicine_id=? AND quantity>0 "
                "AND (expiry_date IS NULL OR expiry_date >= date('now'))",
                (chosen_batch, mid),
            ).fetchone()
            if batch is None:
                db.execute("DELETE FROM sales WHERE id=?", (sid,))
                db.execute("DELETE FROM sale_items WHERE sale_id=?", (sid,))
                db.commit()
                return jsonify({"error": f"Selected lot for {med['name']} is unavailable or expired."}), 400
            if qty > batch["quantity"]:
                db.execute("DELETE FROM sales WHERE id=?", (sid,))
                db.execute("DELETE FROM sale_items WHERE sale_id=?", (sid,))
                db.commit()
                return jsonify({"error": f"Only {batch['quantity']} in the selected lot of {med['name']}."}), 400
            allocations = [{"batch": batch, "take": qty}]
        else:
            allocations, remaining = fefo_allocate(db, mid, qty)
            if remaining > 0:
                db.execute("DELETE FROM sales WHERE id=?", (sid,))
                db.execute("DELETE FROM sale_items WHERE sale_id=?", (sid,))
                db.commit()
                return jsonify(
                    {"error": f"Insufficient stock for {med['name']}. Short by {remaining}."}
                ), 400
        for a in allocations:
            b = a["batch"]
            take = a["take"]
            new_qty = b["quantity"] - take
            db.execute("UPDATE batches SET quantity=? WHERE id=?", (new_qty, b["id"]))
            db.execute(
                "INSERT INTO sale_items (sale_id, medicine_id, batch_id, quantity, unit_price, total) "
                "VALUES (?,?,?,?,?,?)",
                (sid, mid, b["id"], take, unit_price, round(take * unit_price, 2)),
            )
            db.execute(
                "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, ref_id, note, user_id) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (mid, b["id"], "sale", -take, new_qty, "sale", sid, f"Sale #{sid}", request.headers.get("X-User-Id") or None),
            )
            total += take * unit_price
    net = round(total - discount, 2)
    db.execute("UPDATE sales SET total=? WHERE id=?", (net, sid))
    db.commit()
    return jsonify({"id": sid, "total": net})


@sales_bp.route("/sales/<int:sid>", methods=["DELETE"])
@admin_required
def delete_sale(sid):
    """Delete a sale and return stock to batches."""
    db = get_db()
    items = db.execute(
        "SELECT * FROM sale_items WHERE sale_id=?", (sid,)
    ).fetchall()
    for it in items:
        batch = db.execute("SELECT * FROM batches WHERE id=?", (it["batch_id"],)).fetchone()
        if batch:
            new_qty = batch["quantity"] + it["quantity"]
            db.execute("UPDATE batches SET quantity=? WHERE id=?", (new_qty, batch["id"]))
            db.execute(
                "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, ref_id, note) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (it["medicine_id"], batch["id"], "sale_reverse", it["quantity"], new_qty, "sale_reverse", sid, "Sale deleted"),
            )
    db.execute("DELETE FROM sale_items WHERE sale_id=?", (sid,))
    db.execute("DELETE FROM sales WHERE id=?", (sid,))
    db.commit()
    return jsonify({"ok": True})
