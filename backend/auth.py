import functools
from flask import Blueprint, request, jsonify, session, g

from backend.db import get_db, verify_password, hash_password

auth_bp = Blueprint("auth", __name__, url_prefix="/api")


def login_required(f):
    @functools.wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required"}), 401
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id=?", (session["user_id"],)
        ).fetchone()
        if g.user is None:
            session.clear()
            return jsonify({"error": "Authentication required"}), 401
        return f(*args, **kwargs)

    return wrapped


def admin_required(f):
    @functools.wraps(f)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Authentication required"}), 401
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id=?", (session["user_id"],)
        ).fetchone()
        if g.user is None or g.user["role"] != "admin":
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)

    return wrapped


@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return jsonify({"error": "Username and password required"}), 400
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    if user is None or not verify_password(password, user["password_hash"]):
        return jsonify({"error": "Invalid username or password"}), 401
    session.clear()
    session["user_id"] = user["id"]
    return jsonify(
        {"id": user["id"], "username": user["username"], "role": user["role"], "full_name": user["full_name"]}
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


@auth_bp.route("/me")
def me():
    if "user_id" not in session:
        return jsonify({"user": None})
    user = get_db().execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()
    if user is None:
        return jsonify({"user": None})
    return jsonify(
        {"user": {"id": user["id"], "username": user["username"], "role": user["role"], "full_name": user["full_name"]}}
    )


@auth_bp.route("/users", methods=["GET"])
@admin_required
def list_users():
    rows = get_db().execute("SELECT id, username, role, full_name FROM users ORDER BY id").fetchall()
    return jsonify([dict(r) for r in rows])


@auth_bp.route("/users", methods=["POST"])
@admin_required
def create_user():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    role = data.get("role") or "cashier"
    full_name = data.get("full_name") or ""
    if not username or len(password) < 4:
        return jsonify({"error": "Username required, password at least 4 chars"}), 400
    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password_hash, role, full_name) VALUES (?,?,?,?)",
            (username, hash_password(password), role, full_name),
        )
        db.commit()
    except Exception as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@auth_bp.route("/users/<int:uid>", methods=["DELETE"])
@admin_required
def delete_user(uid):
    if uid == session["user_id"]:
        return jsonify({"error": "Cannot delete your own account"}), 400
    get_db().execute("DELETE FROM users WHERE id=?", (uid,))
    get_db().commit()
    return jsonify({"ok": True})
