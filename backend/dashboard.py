from datetime import date, timedelta
from flask import Blueprint, jsonify
from backend.auth import login_required
from backend.db import get_db

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


@dashboard_bp.route("/daily")
@login_required
def daily():
    """End-of-day summary: today's sales, units sold, purchases, movements."""
    db = get_db()
    today = date.today().isoformat()

    sales = db.execute(
        "SELECT s.id, s.sale_date, s.customer_name, s.total FROM sales s "
        "WHERE s.sale_date=? ORDER BY s.id DESC",
        (today,),
    ).fetchall()
    sales_total = sum(r["total"] for r in sales)

    items = db.execute(
        "SELECT m.name, m.category, SUM(si.quantity) as qty, "
        "ROUND(SUM(si.total),2) as revenue "
        "FROM sale_items si JOIN sales s ON s.id=si.sale_id "
        "JOIN medicines m ON m.id=si.medicine_id "
        "WHERE s.sale_date=? GROUP BY m.id ORDER BY qty DESC",
        (today,),
    ).fetchall()
    units_sold = sum(r["qty"] for r in items)

    purchases = db.execute(
        "SELECT id, invoice_no, total, note FROM purchases WHERE purchase_date=? ORDER BY id DESC",
        (today,),
    ).fetchall()
    purchases_total = sum(r["total"] for r in purchases)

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
            "sales_count": len(sales),
            "sales_total": round(sales_total, 2),
            "units_sold": units_sold,
            "items": [dict(r) for r in items],
            "recent_sales": [dict(r) for r in sales],
            "purchases_count": len(purchases),
            "purchases_total": round(purchases_total, 2),
            "purchases": [dict(r) for r in purchases],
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

    sales_today = db.execute(
        "SELECT COALESCE(SUM(total),0) as v FROM sales WHERE sale_date=?", (today,)
    ).fetchone()["v"]

    sales_week = db.execute(
        "SELECT COALESCE(SUM(total),0) as v FROM sales WHERE sale_date >= date('now','-6 days')"
    ).fetchone()["v"]

    recent_sales = db.execute(
        "SELECT id, sale_date, customer_name, total FROM sales ORDER BY id DESC LIMIT 8"
    ).fetchall()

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
            "sales_today": round(sales_today, 2),
            "sales_week": round(sales_week, 2),
            "recent_sales": [dict(r) for r in recent_sales],
            "category_stock": [dict(r) for r in category_stock],
        }
    )
