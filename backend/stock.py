from datetime import date, timedelta
from flask import Blueprint, request, jsonify
from backend.auth import login_required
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
