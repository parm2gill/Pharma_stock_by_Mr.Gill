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
