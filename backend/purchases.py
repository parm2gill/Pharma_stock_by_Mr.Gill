from datetime import date
from flask import Blueprint, request, jsonify
from backend.auth import login_required, admin_required
from backend.db import get_db

purchases_bp = Blueprint("purchases", __name__, url_prefix="/api")


@purchases_bp.route("/purchases")
@login_required
def list_purchases():
    rows = get_db().execute(
        "SELECT p.*, s.name as supplier_name, u.username "
        "FROM purchases p LEFT JOIN suppliers s ON s.id=p.supplier_id "
        "LEFT JOIN users u ON u.id=p.user_id ORDER BY p.id DESC LIMIT 200"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@purchases_bp.route("/purchases/<int:pid>")
@login_required
def purchase_detail(pid):
    db = get_db()
    p = db.execute(
        "SELECT p.*, s.name as supplier_name FROM purchases p "
        "LEFT JOIN suppliers s ON s.id=p.supplier_id WHERE p.id=?",
        (pid,),
    ).fetchone()
    if p is None:
        return jsonify({"error": "Not found"}), 404
    items = db.execute(
        "SELECT pi.*, m.name as medicine_name FROM purchase_items pi "
        "JOIN medicines m ON m.id=pi.medicine_id WHERE pi.purchase_id=?",
        (pid,),
    ).fetchall()
    return jsonify({"purchase": dict(p), "items": [dict(r) for r in items]})


@purchases_bp.route("/purchases", methods=["POST"])
@admin_required
def create_purchase():
    """Record a purchase. Each item can create/replenish a batch (lot)."""
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if not items:
        return jsonify({"error": "No items in purchase"}), 400
    db = get_db()
    pdate = data.get("purchase_date") or date.today().isoformat()
    cur = db.execute(
        "INSERT INTO purchases (supplier_id, purchase_date, invoice_no, total, note, user_id) "
        "VALUES (?,?,?,?,?,?)",
        (
            data.get("supplier_id"),
            pdate,
            data.get("invoice_no"),
            0,
            data.get("note"),
            request.headers.get("X-User-Id") or None,
        ),
    )
    pid = cur.lastrowid
    total = 0
    for it in items:
        mid = it.get("medicine_id")
        qty = float(it.get("quantity") or 0)
        cost = float(it.get("unit_cost") or 0)
        expiry = it.get("expiry_date")
        batch_ref = it.get("batch_ref")
        if qty <= 0 or not mid:
            continue
        line_total = round(qty * cost, 2)
        total += line_total
        db.execute(
            "INSERT INTO purchase_items (purchase_id, medicine_id, batch_ref, expiry_date, quantity, unit_cost, total) "
            "VALUES (?,?,?,?,?,?,?)",
            (pid, mid, batch_ref, expiry, qty, cost, line_total),
        )
        # find existing batch to top up, else create new lot
        batch = None
        if batch_ref:
            batch = db.execute(
                "SELECT * FROM batches WHERE medicine_id=? AND batch_ref=?",
                (mid, batch_ref),
            ).fetchone()
        if batch is None:
            cur2 = db.execute(
                "INSERT INTO batches (medicine_id, batch_ref, quantity, initial_qty, expiry_date, purchase_price) "
                "VALUES (?,?,?,?,?,?)",
                (mid, batch_ref, qty, qty, expiry, cost),
            )
            bid = cur2.lastrowid
            balance = qty
        else:
            db.execute(
                "UPDATE batches SET quantity=quantity+?, purchase_price=?, expiry_date=COALESCE(?, expiry_date) "
                "WHERE id=?",
                (qty, cost, expiry, batch["id"]),
            )
            bid = batch["id"]
            balance = batch["quantity"] + qty
        db.execute(
            "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, ref_id, note, user_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (mid, bid, "purchase", qty, balance, "purchase", pid, f"Purchase #{pid}", request.headers.get("X-User-Id") or None),
        )
    db.execute("UPDATE purchases SET total=? WHERE id=?", (round(total, 2), pid))
    db.commit()
    return jsonify({"id": pid, "total": round(total, 2)})


@purchases_bp.route("/purchases/<int:pid>", methods=["DELETE"])
@admin_required
def delete_purchase(pid):
    """Delete a purchase and reverse the stock it added."""
    db = get_db()
    items = db.execute(
        "SELECT * FROM purchase_items WHERE purchase_id=?", (pid,)
    ).fetchall()
    for it in items:
        batch = None
        if it["batch_ref"]:
            batch = db.execute(
                "SELECT * FROM batches WHERE medicine_id=? AND batch_ref=?",
                (it["medicine_id"], it["batch_ref"]),
            ).fetchone()
        else:
            batch = db.execute(
                "SELECT * FROM batches WHERE medicine_id=? AND expiry_date=? AND batch_ref IS NULL",
                (it["medicine_id"], it["expiry_date"]),
            ).fetchone()
        if batch:
            new_qty = batch["quantity"] - it["quantity"]
            if new_qty < 0:
                new_qty = 0
            db.execute("UPDATE batches SET quantity=? WHERE id=?", (new_qty, batch["id"]))
            db.execute(
                "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, ref_id, note) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (it["medicine_id"], batch["id"], "purchase_reverse", -it["quantity"], new_qty, "purchase_reverse", pid, "Purchase deleted"),
            )
    db.execute("DELETE FROM sale_items WHERE sale_id IN (SELECT id FROM sales WHERE id=?)", (pid,))
    db.execute("DELETE FROM purchase_items WHERE purchase_id=?", (pid,))
    db.execute("DELETE FROM purchases WHERE id=?", (pid,))
    db.commit()
    return jsonify({"ok": True})
