import csv
import io
from datetime import date, timedelta
from flask import Blueprint, request, jsonify, Response, send_file
from backend.auth import login_required, admin_required
from backend.db import get_db, manual_backup, list_backups

reports_bp = Blueprint("reports", __name__, url_prefix="/api")


def build_report_data(report_type):
    db = get_db()
    today = date.today().isoformat()
    if report_type == "stock":
        rows = db.execute(
            "SELECT m.name, m.category, m.sku, b.batch_ref, b.quantity, b.expiry_date, "
            "COALESCE(b.purchase_price, m.purchase_price, 0) as cost, "
            "ROUND(COALESCE(b.purchase_price, m.purchase_price, 0) * b.quantity, 2) as value "
            "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
            "WHERE b.quantity>0 ORDER BY m.name"
        ).fetchall()
        headers = ["Name", "Category", "SKU", "Batch", "Qty", "Expiry", "Unit Cost", "Value"]
        return headers, [[r["name"], r["category"], r["sku"], r["batch_ref"], r["quantity"], r["expiry_date"], r["cost"], r["value"]] for r in rows]
    if report_type == "expiry":
        rows = db.execute(
            "SELECT m.name, m.category, b.batch_ref, b.quantity, b.expiry_date, "
            "CASE WHEN b.expiry_date < ? THEN 'EXPIRED' WHEN b.expiry_date <= date('now','+30 days') THEN '30 days' "
            "WHEN b.expiry_date <= date('now','+60 days') THEN '60 days' ELSE 'safe' END as status "
            "FROM batches b JOIN medicines m ON m.id=b.medicine_id "
            "WHERE b.quantity>0 AND b.expiry_date IS NOT NULL ORDER BY b.expiry_date",
            (today,),
        ).fetchall()
        headers = ["Name", "Category", "Batch", "Qty", "Expiry", "Status"]
        return headers, [[r["name"], r["category"], r["batch_ref"], r["quantity"], r["expiry_date"], r["status"]] for r in rows]
    if report_type == "lowstock":
        rows = db.execute(
            "SELECT m.name, m.category, m.reorder_level, COALESCE(SUM(b.quantity),0) as stock, "
            "COALESCE(SUM(b.quantity),0) - m.reorder_level as gap "
            "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
            "WHERE m.is_active=1 AND m.reorder_level>0 GROUP BY m.id HAVING stock <= m.reorder_level "
            "ORDER BY stock ASC"
        ).fetchall()
        headers = ["Name", "Category", "Reorder Level", "Stock", "Gap"]
        return headers, [[r["name"], r["category"], r["reorder_level"], r["stock"], r["gap"]] for r in rows]
    if report_type == "movements":
        rows = db.execute(
            "SELECT sm.id, m.name, b.batch_ref, sm.movement_type, sm.quantity, sm.balance, sm.note, sm.created_at "
            "FROM stock_movements sm JOIN medicines m ON m.id=sm.medicine_id "
            "LEFT JOIN batches b ON b.id=sm.batch_id ORDER BY sm.id DESC LIMIT 1000"
        ).fetchall()
        headers = ["ID", "Medicine", "Batch", "Type", "Qty", "Balance", "Note", "Time"]
        return headers, [[r["id"], r["name"], r["batch_ref"], r["movement_type"], r["quantity"], r["balance"], r["note"], r["created_at"]] for r in rows]
    if report_type in ("sales", "daily"):
        date_filter = "s.sale_date=?" if report_type == "daily" else "1=1"
        params = (today,) if report_type == "daily" else ()
        rows = db.execute(
            "SELECT s.id, s.sale_date, s.customer_name, m.name, si.quantity, si.unit_price, si.total "
            "FROM sale_items si JOIN sales s ON s.id=si.sale_id "
            "JOIN medicines m ON m.id=si.medicine_id WHERE " + date_filter + " "
            "ORDER BY s.id DESC, si.id ASC",
            params,
        ).fetchall()
        headers = ["Sale ID", "Date", "Customer", "Medicine", "Qty", "Price", "Total"]
        return headers, [[r["id"], r["sale_date"], r["customer_name"], r["name"], r["quantity"], r["unit_price"], r["total"]] for r in rows]
    if report_type == "purchases":
        rows = db.execute(
            "SELECT p.id, p.purchase_date, p.invoice_no, s.name as supplier, p.note, p.total "
            "FROM purchases p LEFT JOIN suppliers s ON s.id=p.supplier_id "
            "ORDER BY p.id DESC LIMIT 1000"
        ).fetchall()
        headers = ["Purchase ID", "Date", "Invoice", "Supplier", "Note", "Total"]
        return headers, [[r["id"], r["purchase_date"], r["invoice_no"], r["supplier"], r["note"], r["total"]] for r in rows]
    return None, None


@reports_bp.route("/backup", methods=["POST"])
@admin_required
def backup_now():
    path = manual_backup()
    if not path:
        return jsonify({"error": "No database to back up"}), 400
    return jsonify({"message": f"Backup created: {path.split('/')[-1]}"})


@reports_bp.route("/backups")
@login_required
def backup_list():
    return jsonify(list_backups())


@reports_bp.route("/backups/<name>")
@login_required
def backup_download(name):
    import os
    from backend.db import BACKUP_DIR

    if "/" in name or "\\" in name or not name.endswith(".db"):
        return jsonify({"error": "Invalid name"}), 400
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        return jsonify({"error": "Backup not found"}), 404
    return send_file(path, as_attachment=True, download_name=name)


@reports_bp.route("/import", methods=["POST"])
@admin_required
def import_excel_route():
    """Replace all stock from an uploaded Excel file (Final_medicine_stock.xlsx format)."""
    import tempfile
    import os
    from import_excel import run_import

    f = request.files.get("file")
    if f is None or not f.filename.lower().endswith(".xlsx"):
        return jsonify({"error": "Upload a .xlsx file"}), 400
    db = get_db()
    path = os.path.join(tempfile.gettempdir(), "pharma_upload.xlsx")
    f.save(path)
    try:
        meds, lots, skipped = run_import(path, db)
    except Exception as e:
        return jsonify({"error": f"Import failed: {e}"}), 400
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return jsonify({"medicines": meds, "lots": lots, "skipped": skipped})


@reports_bp.route("/reports/<report_type>/csv")
@login_required
def report_csv(report_type):
    headers, data = build_report_data(report_type)
    if headers is None:
        return jsonify({"error": "Unknown report type"}), 400
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(data)
    out = buf.getvalue()
    return Response(
        out,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={report_type}_report.csv"},
    )


@reports_bp.route("/reports/<report_type>/excel")
@login_required
def report_excel(report_type):
    from openpyxl import Workbook

    headers, data = build_report_data(report_type)
    if headers is None:
        return jsonify({"error": "Unknown report type"}), 400
    wb = Workbook()
    ws = wb.active
    ws.title = report_type
    ws.append(headers)
    for row in data:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={report_type}_report.xlsx"},
    )
