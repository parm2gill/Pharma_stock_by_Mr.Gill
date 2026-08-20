import csv
import io
import os
import shutil
from datetime import date, datetime, timedelta
from flask import Blueprint, request, jsonify, Response, send_file
from backend.auth import login_required, admin_required
from backend.db import get_db, manual_backup, list_backups, BACKUP_DIR, DB_PATH

reports_bp = Blueprint("reports", __name__, url_prefix="/api")


@reports_bp.route("/sync/status")
@login_required
def sync_status():
    from backend.gdrive import get_sync_status, _has_credentials, get_auth_status
    status = get_sync_status()
    status["credentials"] = _has_credentials()
    auth = get_auth_status()
    if auth["in_progress"]:
        status["auth_in_progress"] = True
    elif auth["success"] is True:
        status = get_sync_status()
        status["credentials"] = True
    elif auth["success"] is False:
        status["auth_error"] = auth["error"]
    return jsonify(status)


@reports_bp.route("/sync/connect", methods=["POST"])
@admin_required
def sync_connect():
    from backend.gdrive import start_auth
    success, error = start_auth()
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"message": "Browser opened for Google authorization. Complete sign-in and return here."})


@reports_bp.route("/sync/upload", methods=["POST"])
@admin_required
def sync_upload():
    from backend.gdrive import upload_backup
    from backend.db import manual_backup as make_backup
    path = make_backup()
    if not path:
        return jsonify({"error": "Failed to create backup"}), 400
    result, error = upload_backup(path)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"message": "Backup uploaded to Google Drive", "file": result})


@reports_bp.route("/sync/backups")
@admin_required
def sync_list_backups():
    from backend.gdrive import list_backups as gdrive_list
    backups, error = gdrive_list()
    if error:
        return jsonify({"error": error}), 400
    return jsonify(backups)


@reports_bp.route("/sync/download", methods=["POST"])
@admin_required
def sync_download():
    from backend.gdrive import download_backup
    data = request.get_json() or {}
    file_id = data.get("file_id")
    if not file_id:
        return jsonify({"error": "Missing file_id"}), 400

    from backend.db import DB_PATH as current_db
    backup_path = current_db + ".restore"
    success, error = download_backup(file_id, backup_path)
    if error:
        return jsonify({"error": error}), 400

    pre_path = os.path.join(BACKUP_DIR, f"pre_restore_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    os.makedirs(BACKUP_DIR, exist_ok=True)
    shutil.copy2(current_db, pre_path)
    shutil.move(backup_path, current_db)

    return jsonify({"message": "Database restored from Google Drive backup", "backup": os.path.basename(pre_path)})


@reports_bp.route("/sync/delete", methods=["POST"])
@admin_required
def sync_delete():
    from backend.gdrive import delete_backup
    data = request.get_json() or {}
    file_id = data.get("file_id")
    if not file_id:
        return jsonify({"error": "Missing file_id"}), 400
    success, error = delete_backup(file_id)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"message": "Backup deleted from Google Drive"})


@reports_bp.route("/sync/disconnect", methods=["POST"])
@admin_required
def sync_disconnect():
    from backend.gdrive import disconnect
    disconnect()
    return jsonify({"message": "Disconnected from Google Drive"})


def build_report_data(report_type, start=None, end=None):
    db = get_db()
    today = date.today().isoformat()
    if report_type == "stock":
        rows = db.execute(
            "SELECT m.name, m.category, b.initial_qty, b.quantity, b.expiry_date "
            "FROM medicines m LEFT JOIN batches b ON b.medicine_id=m.id "
            "WHERE b.quantity>0 ORDER BY m.name"
        ).fetchall()
        headers = ["Name", "Category", "Opening Stock", "Balance remaining", "Expiry"]
        return headers, [[r["name"], r["category"], r["initial_qty"], r["quantity"], r["expiry_date"]] for r in rows]
    if report_type == "expiry":
        sql = (
            "SELECT m.name, m.category, b.batch_ref, b.quantity, b.expiry_date, "
            "CASE WHEN b.expiry_date < ? THEN 'EXPIRED' WHEN b.expiry_date <= date('now','+30 days') THEN '30 days' "
            "WHEN b.expiry_date <= date('now','+60 days') THEN '60 days' ELSE 'safe' END as status "
            "FROM batches b JOIN medicines m ON m.id=b.medicine_id "
            "WHERE b.quantity>0 AND b.expiry_date IS NOT NULL"
        )
        params = [today]
        if start:
            sql += " AND b.expiry_date >= ?"
            params.append(start)
        if end:
            sql += " AND b.expiry_date <= ?"
            params.append(end)
        sql += " ORDER BY b.expiry_date"
        rows = db.execute(sql, params).fetchall()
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
        sql = (
            "SELECT sm.id, m.name, b.batch_ref, sm.movement_type, sm.quantity, sm.balance, sm.note, sm.created_at "
            "FROM stock_movements sm JOIN medicines m ON m.id=sm.medicine_id "
            "LEFT JOIN batches b ON b.id=sm.batch_id WHERE 1=1"
        )
        params = []
        if start:
            sql += " AND date(sm.created_at) >= ?"
            params.append(start)
        if end:
            sql += " AND date(sm.created_at) <= ?"
            params.append(end)
        sql += " ORDER BY sm.id DESC LIMIT 1000"
        rows = db.execute(sql, params).fetchall()
        headers = ["ID", "Medicine", "Batch", "Type", "Qty", "Balance", "Note", "Time"]
        return headers, [[r["id"], r["name"], r["batch_ref"], r["movement_type"], r["quantity"], r["balance"], r["note"], r["created_at"]] for r in rows]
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
    if "/" in name or "\\" in name or not name.endswith(".db"):
        return jsonify({"error": "Invalid name"}), 400
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        return jsonify({"error": "Backup not found"}), 404
    return send_file(path, as_attachment=True, download_name=name)


@reports_bp.route("/import", methods=["POST"])
@admin_required
def import_excel_route():
    """Merge stock from an uploaded Excel file into the existing database.

    New medicines/batches are added and quantities of existing ones are updated.
    Existing sales, purchases and suppliers are preserved.
    """
    import tempfile
    import os
    from import_excel import run_import

    f = request.files.get("file")
    if f is None or not f.filename.lower().endswith(".xlsx"):
        return jsonify({"error": "Upload a .xlsx file"}), 400
    db = get_db()
    path = os.path.join(tempfile.gettempdir(), "pharma_upload.xlsx")
    f.save(path)
    pre_path = None
    try:
        from backend.db import BACKUP_DIR, DB_PATH

        os.makedirs(BACKUP_DIR, exist_ok=True)
        pre_path = os.path.join(BACKUP_DIR, f"pre_import_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
        shutil.copy2(DB_PATH, pre_path)
        result = run_import(path, db)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": f"Import failed: {e}"}), 400
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    result["backup"] = os.path.basename(pre_path) if pre_path else None
    return jsonify(result)


@reports_bp.route("/reports/<report_type>/csv")
@login_required
def report_csv(report_type):
    headers, data = build_report_data(report_type, request.args.get("start"), request.args.get("end"))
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

    headers, data = build_report_data(report_type, request.args.get("start"), request.args.get("end"))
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
