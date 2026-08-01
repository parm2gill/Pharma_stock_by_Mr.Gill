from flask import Blueprint, request, jsonify
from backend.auth import login_required, admin_required
from backend.db import get_db

inventory_bp = Blueprint("inventory", __name__, url_prefix="/api")


@inventory_bp.route("/categories")
@login_required
def categories():
    rows = get_db().execute(
        "SELECT category, COUNT(*) as count, "
        "COALESCE(SUM((SELECT SUM(quantity) FROM batches b WHERE b.medicine_id = m.id)),0) as units "
        "FROM medicines m GROUP BY category ORDER BY category"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@inventory_bp.route("/medicines")
@login_required
def list_medicines():
    q = (request.args.get("q") or "").strip()
    barcode = (request.args.get("barcode") or "").strip()
    category = request.args.get("category") or ""
    sql = (
        "SELECT m.*, s.name as supplier_name, "
        "COALESCE((SELECT SUM(quantity) FROM batches b WHERE b.medicine_id=m.id),0) as stock_qty, "
        "(SELECT COUNT(*) FROM batches b WHERE b.medicine_id=m.id AND b.quantity>0) as active_batches "
        "FROM medicines m LEFT JOIN suppliers s ON s.id=m.supplier_id WHERE 1=1"
    )
    params = []
    if q:
        sql += " AND (m.name LIKE ? OR m.sku LIKE ? OR m.barcode LIKE ?)"
        like = f"%{q}%"
        params += [like, like, like]
    if barcode:
        sql += " AND (m.barcode=? OR m.sku=?)"
        params += [barcode, barcode]
    if category:
        sql += " AND m.category=?"
        params.append(category)
    sql += " ORDER BY m.name"
    rows = get_db().execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows])


@inventory_bp.route("/barcode/<code>")
@login_required
def barcode_lookup(code):
    """Look up a medicine by barcode or SKU. 404 if not found (so scanner can offer to add it)."""
    code = code.strip()
    med = get_db().execute(
        "SELECT m.*, s.name as supplier_name, "
        "COALESCE((SELECT SUM(quantity) FROM batches b WHERE b.medicine_id=m.id),0) as stock_qty, "
        "(SELECT COUNT(*) FROM batches b WHERE b.medicine_id=m.id AND b.quantity>0) as active_batches "
        "FROM medicines m LEFT JOIN suppliers s ON s.id=m.supplier_id "
        "WHERE m.barcode=? OR m.sku=?",
        (code, code),
    ).fetchone()
    if med is None:
        return jsonify({"error": "Not found"}), 404
    return jsonify(dict(med))


@inventory_bp.route("/medicines", methods=["POST"])
@admin_required
def add_medicine():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    if not name or not category:
        return jsonify({"error": "Name and category required"}), 400
    db = get_db()
    cur = db.execute(
        "INSERT INTO medicines (sku, name, category, unit, pack_size, reorder_level, price, purchase_price, supplier_id, barcode) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            data.get("sku") or None,
            name,
            category,
            data.get("unit") or "unit",
            data.get("pack_size"),
            data.get("reorder_level") or 0,
            data.get("price") or 0,
            data.get("purchase_price") or 0,
            data.get("supplier_id") or None,
            data.get("barcode") or None,
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid})


@inventory_bp.route("/medicines/<int:mid>", methods=["PUT"])
@admin_required
def update_medicine(mid):
    data = request.get_json(silent=True) or {}
    db = get_db()
    db.execute(
        "UPDATE medicines SET name=?, category=?, unit=?, pack_size=?, reorder_level=?, price=?, purchase_price=?, supplier_id=?, is_active=?, sku=?, barcode=? "
        "WHERE id=?",
        (
            data.get("name") or "",
            data.get("category") or "",
            data.get("unit") or "unit",
            data.get("pack_size"),
            data.get("reorder_level") or 0,
            data.get("price") or 0,
            data.get("purchase_price") or 0,
            data.get("supplier_id") or None,
            data.get("is_active", 1),
            data.get("sku") or None,
            data.get("barcode") or None,
            mid,
        ),
    )
    db.commit()
    return jsonify({"ok": True})


@inventory_bp.route("/medicines/<int:mid>", methods=["DELETE"])
@admin_required
def delete_medicine(mid):
    db = get_db()
    db.execute("DELETE FROM batches WHERE medicine_id=?", (mid,))
    db.execute("DELETE FROM medicines WHERE id=?", (mid,))
    db.commit()
    return jsonify({"ok": True})


@inventory_bp.route("/medicines/<int:mid>/batches")
@login_required
def medicine_batches(mid):
    rows = get_db().execute(
        "SELECT * FROM batches WHERE medicine_id=? ORDER BY expiry_date", (mid,)
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@inventory_bp.route("/medicines/<int:mid>/batches", methods=["POST"])
@admin_required
def add_batch(mid):
    data = request.get_json(silent=True) or {}
    db = get_db()
    qty = float(data.get("quantity") or 0)
    cur = db.execute(
        "INSERT INTO batches (medicine_id, batch_ref, quantity, initial_qty, expiry_date, purchase_price, location) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            mid,
            data.get("batch_ref"),
            qty,
            qty,
            data.get("expiry_date"),
            data.get("purchase_price"),
            data.get("location"),
        ),
    )
    if qty != 0:
        db.execute(
            "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note, user_id) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (mid, cur.lastrowid, "opening", qty, qty, "batch", "Manual batch entry", None),
        )
    db.commit()
    return jsonify({"id": cur.lastrowid})


@inventory_bp.route("/batches/<int:bid>", methods=["DELETE"])
@admin_required
def delete_batch(bid):
    db = get_db()
    batch = db.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    if batch is None:
        return jsonify({"error": "Not found"}), 404
    db.execute("DELETE FROM batches WHERE id=?", (bid,))
    db.commit()
    return jsonify({"ok": True})


@inventory_bp.route("/suppliers")
@login_required
def list_suppliers():
    rows = get_db().execute("SELECT * FROM suppliers ORDER BY name").fetchall()
    return jsonify([dict(r) for r in rows])


@inventory_bp.route("/suppliers", methods=["POST"])
@admin_required
def add_supplier():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Supplier name required"}), 400
    db = get_db()
    cur = db.execute(
        "INSERT INTO suppliers (name, contact_person, phone, email, address) VALUES (?,?,?,?,?)",
        (
            name,
            data.get("contact_person"),
            data.get("phone"),
            data.get("email"),
            data.get("address"),
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid})


@inventory_bp.route("/suppliers/<int:sid>", methods=["PUT"])
@admin_required
def update_supplier(sid):
    data = request.get_json(silent=True) or {}
    db = get_db()
    db.execute(
        "UPDATE suppliers SET name=?, contact_person=?, phone=?, email=?, address=? WHERE id=?",
        (
            data.get("name") or "",
            data.get("contact_person"),
            data.get("phone"),
            data.get("email"),
            data.get("address"),
            sid,
        ),
    )
    db.commit()
    return jsonify({"ok": True})


@inventory_bp.route("/suppliers/<int:sid>", methods=["DELETE"])
@admin_required
def delete_supplier(sid):
    db = get_db()
    db.execute("DELETE FROM suppliers WHERE id=?", (sid,))
    db.commit()
    return jsonify({"ok": True})
