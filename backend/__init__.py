import os
import threading
import time
from datetime import datetime
from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS


def create_app():
    app = Flask(
        __name__,
        static_folder=os.path.join(os.path.dirname(__file__), "../static"),
        static_url_path="/static",
    )
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "pharmacy-v2-dev-secret")
    CORS(app)

    from backend import db

    db.init_db()
    app.teardown_appcontext(db.close_db)

    from backend.auth import auth_bp
    from backend.inventory import inventory_bp
    from backend.stock import stock_bp
    from backend.purchases import purchases_bp
    from backend.sales import sales_bp
    from backend.reports import reports_bp
    from backend.dashboard import dashboard_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(stock_bp)
    app.register_blueprint(purchases_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(dashboard_bp)

    if os.environ.get("VERCEL") != "1":
        _start_backup_scheduler(app)

    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal server error"}), 500

    return app


def _start_backup_scheduler(app):
    """Create one backup per day (at startup and every few hours if missed)."""
    from backend.db import daily_backup

    def worker():
        last_day = None
        while True:
            today = datetime.now().strftime("%Y%m%d")
            if last_day != today:
                try:
                    with app.app_context():
                        daily_backup()
                except Exception:
                    pass
                last_day = today
            time.sleep(1800)

    try:
        with app.app_context():
            daily_backup()
    except Exception:
        pass
    t = threading.Thread(target=worker, daemon=True)
    t.start()
