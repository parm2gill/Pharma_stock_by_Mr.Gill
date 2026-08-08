from datetime import date, timedelta
from flask import Blueprint, jsonify
from backend.auth import login_required
from backend.db import get_db

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


@dashboard_bp.route("/daily")
@login_required
def daily():
    """End-of-day summary: today's stock movements."""
    db = get_db()
    today = date.today().isoformat()

    movements = db.execute(
        "SELECT movement_type, SUM(quantity) as qty FROM stock_movements "
        "WHERE date(created_at)=? GROUP BY movement_type",
        (today,),
    ).fetchall()

    writeoffs = db.execute(
        "SELECT COALESCE(SUM(-quantity),0) as qty FROM stock_movements "
        "WHERE date(created_at)=? AND movement_type='writeoff'",
        (today,),
    ).fetchone()["qty"]

    return jsonify(
        {
            "date": today,
            "movements": [{"type": r["movement_type"], "qty": r["qty"]} for r in movements],
            "writeoffs": writeoffs,
        }
    )


@dashboard_bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    today = date.today().isoformat()
    in60 = (date.today() + timedelta(days=60)).isoformat()

    total_medicines = db.execute(
        "SELECT COUNT(*) as c FROM medicines WHERE is_active=1"
    ).fetchone()["c"]

    total_stock = db.execute(
        "SELECT COALESCE(SUM(quantity),0) as c FROM batches"
    ).fetchone()["c"]

    total_batches = db.execute(
        "SELECT COUNT(*) as c FROM batches WHERE quantity>0"
    ).fetchone()["c"]

    expired_count = db.execute(
        "SELECT COALESCE(SUM(quantity),0) as c FROM batches WHERE expiry_date IS NOT NULL AND expiry_date < ?",
        (today,),
    ).fetchone()["c"]

    expiring_count = db.execute(
        "SELECT COALESCE(SUM(quantity),0) as c FROM batches WHERE expiry_date BETWEEN ? AND ?",
        (today, in60),
    ).fetchone()["c"]

    valuation = db.execute(
        "SELECT COALESCE(SUM(b.quantity * COALESCE(b.purchase_price, m.purchase_price, 0)),0) as v "
        "FROM batches b JOIN medicines m ON m.id=b.medicine_id WHERE b.quantity>0"
    ).fetchone()["v"]

    low_stock_count = db.execute(
        "SELECT COUNT(*) as c FROM (SELECT m.id FROM medicines m "
        "LEFT JOIN batches b ON b.medicine_id=m.id WHERE m.is_active=1 AND m.reorder_level>0 "
        "GROUP BY m.id HAVING COALESCE(SUM(b.quantity),0) <= m.reorder_level)"
    ).fetchone()["c"]

    category_stock = db.execute(
        "SELECT m.category, COALESCE(SUM(b.quantity),0) as qty "
        "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
        "GROUP BY m.category ORDER BY qty DESC"
    ).fetchall()

    return jsonify(
        {
            "total_medicines": total_medicines,
            "total_stock": round(total_stock, 2),
            "total_batches": total_batches,
            "expired_count": round(expired_count, 2),
            "expiring_count": round(expiring_count, 2),
            "valuation": round(valuation, 2),
            "low_stock_count": low_stock_count,
            "category_stock": [dict(r) for r in category_stock],
        }
    )
