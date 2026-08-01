from datetime import date, timedelta
from flask import Blueprint, request, jsonify
from backend.auth import login_required, admin_required
from backend.db import get_db

stock_bp = Blueprint("stock", __name__, url_prefix="/api")


@stock_bp.route("/stock/lots")
@login_required
def lots():
    q = (request.args.get("q") or "").strip()
    status = request.args.get("status") or ""
    today = date.today().isoformat()
    in60 = (date.today() + timedelta(days=60)).isoformat()
    sql = (
        "SELECT b.id as bid, b.medicine_id, m.name, m.category, b.batch_ref, b.quantity, "
        "b.expiry_date, b.location, COALESCE(b.purchase_price, m.purchase_price, 0) as cost, "
        "m.reorder_level, "
        "(SELECT SUM(bb.quantity) FROM batches bb WHERE bb.medicine_id=m.id) as total_stock "
        "FROM batches b JOIN medicines m ON m.id=b.medicine_id WHERE 1=1"
    )
    params = []
    if q:
        sql += " AND m.name LIKE ?"
        params.append(f"%{q}%")
    if status == "active":
        sql += " AND b.quantity>0"
    elif status == "expired":
        sql += " AND b.expiry_date IS NOT NULL AND b.expiry_date < ?"
        params.append(today)
    elif status == "expiring":
        sql += " AND b.expiry_date BETWEEN ? AND ?"
        params += [today, in60]
    elif status == "low":
        sql += " AND m.reorder_level>0 AND m.id IN (SELECT mm.id FROM medicines mm LEFT JOIN batches bb ON bb.medicine_id=mm.id GROUP BY mm.id HAVING COALESCE(SUM(bb.quantity),0) <= mm.reorder_level)"
    sql += " ORDER BY b.expiry_date IS NULL, b.expiry_date, m.name"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows])


@stock_bp.route("/stock/ledger")
@login_required
def ledger():
    mid = request.args.get("medicine_id")
    sql = (
        "SELECT m.name as medicine, sm.*, b.batch_ref, u.username "
        "FROM stock_movements sm "
        "JOIN medicines m ON m.id=sm.medicine_id "
        "LEFT JOIN batches b ON b.id=sm.batch_id "
        "LEFT JOIN users u ON u.id=sm.user_id "
    )
    params = []
    if mid:
        sql += " WHERE sm.medicine_id=?"
        params.append(mid)
    sql += " ORDER BY sm.id DESC LIMIT 500"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows])


@stock_bp.route("/stock/adjust", methods=["POST"])
@admin_required
def adjust():
    """Manual adjustment (stocktake) - Amazon style count correction."""
    data = request.get_json(silent=True) or {}
    batch_id = data.get("batch_id")
    new_qty = float(data.get("new_quantity"))
    note = data.get("note") or "Stock adjustment"
    db = get_db()
    batch = db.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
    if batch is None:
        return jsonify({"error": "Batch not found"}), 404
    delta = new_qty - batch["quantity"]
    if delta == 0:
        return jsonify({"ok": True, "delta": 0})
    db.execute("UPDATE batches SET quantity=? WHERE id=?", (new_qty, batch_id))
    db.execute(
        "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note, user_id) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            batch["medicine_id"],
            batch_id,
            "adjustment",
            delta,
            new_qty,
            "adjust",
            note,
            request.headers.get("X-User-Id") or None,
        ),
    )
    db.commit()
    return jsonify({"ok": True, "delta": delta})


@stock_bp.route("/stock/writeoff", methods=["POST"])
@admin_required
def writeoff():
    """Write off expired or damaged stock from a batch."""
    data = request.get_json(silent=True) or {}
    batch_id = data.get("batch_id")
    qty = float(data.get("quantity") or 0)
    reason = data.get("reason") or "Expired / damaged"
    db = get_db()
    batch = db.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
    if batch is None:
        return jsonify({"error": "Batch not found"}), 404
    if qty <= 0 or qty > batch["quantity"]:
        return jsonify({"error": "Invalid quantity"}), 400
    new_qty = batch["quantity"] - qty
    db.execute("UPDATE batches SET quantity=? WHERE id=?", (new_qty, batch_id))
    db.execute(
        "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note, user_id) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            batch["medicine_id"],
            batch_id,
            "writeoff",
            -qty,
            new_qty,
            "writeoff",
            reason,
            request.headers.get("X-User-Id") or None,
        ),
    )
    db.commit()
    return jsonify({"ok": True})


@stock_bp.route("/stock/alerts")
@login_required
def alerts():
    db = get_db()
    today = date.today().isoformat()
    in60 = (date.today() + timedelta(days=60)).isoformat()

    low = db.execute(
        "SELECT m.id, m.name, m.category, m.reorder_level, "
        "COALESCE(SUM(b.quantity),0) as stock "
        "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
        "WHERE m.is_active=1 GROUP BY m.id HAVING stock <= m.reorder_level AND m.reorder_level>0 "
        "ORDER BY stock ASC"
    ).fetchall()

    expiring = db.execute(
        "SELECT b.id, b.batch_ref, b.expiry_date, b.quantity, m.name, m.id as medicine_id "
        "FROM batches b JOIN medicines m ON m.id=b.medicine_id "
        "WHERE b.quantity>0 AND b.expiry_date IS NOT NULL AND b.expiry_date BETWEEN ? AND ? "
        "ORDER BY b.expiry_date",
        (today, in60),
    ).fetchall()

    expired = db.execute(
        "SELECT b.id, b.batch_ref, b.expiry_date, b.quantity, m.name, m.id as medicine_id "
        "FROM batches b JOIN medicines m ON m.id=b.medicine_id "
        "WHERE b.quantity>0 AND b.expiry_date IS NOT NULL AND b.expiry_date < ? "
        "ORDER BY b.expiry_date",
        (today,),
    ).fetchall()

    return jsonify(
        {
            "low_stock": [dict(r) for r in low],
            "expiring": [dict(r) for r in expiring],
            "expired": [dict(r) for r in expired],
        }
    )


@stock_bp.route("/stock/valuation")
@login_required
def valuation():
    db = get_db()
    rows = db.execute(
        "SELECT m.id, m.name, m.category, b.batch_ref, b.quantity, "
        "COALESCE(b.purchase_price, m.purchase_price, 0) as cost "
        "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
        "WHERE b.id IS NOT NULL AND b.quantity>0 "
        "ORDER BY m.name"
    ).fetchall()
    total = 0
    items = []
    for r in rows:
        value = round(r["quantity"] * r["cost"], 2)
        total += value
        d = dict(r)
        d["value"] = value
        items.append(d)
    return jsonify({"items": items, "total_value": round(total, 2)})
