import os
import shutil
import sqlite3
from datetime import datetime
from flask import g

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT_DIR, "pharmacy.db")
BACKUP_DIR = os.path.join(ROOT_DIR, "backups")


def _resolve_runtime_paths():
    """On serverless (Vercel) the filesystem is read-only except /tmp, so the
    database must live there. Seed a fresh copy from seed/pharmacy_seed.db if
    present. Data is ephemeral per instance - fine for previews/demos."""
    global DB_PATH, BACKUP_DIR
    if os.environ.get("VERCEL") == "1":
        tmp_db = "/tmp/pharmacy.db"
        if not os.path.exists(tmp_db):
            seed_db = os.path.join(ROOT_DIR, "seed", "pharmacy_seed.db")
            if os.path.exists(seed_db):
                shutil.copy2(seed_db, tmp_db)
        DB_PATH = tmp_db
        BACKUP_DIR = "/tmp/backups"


_resolve_runtime_paths()


def daily_backup():
    """Backup the database to backups/pharmacy-YYYYMMDD.db (idempotent per day)."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    today = datetime.now().strftime("%Y%m%d")
    path = os.path.join(BACKUP_DIR, f"pharmacy-{today}.db")
    if not os.path.exists(path) and os.path.exists(DB_PATH):
        shutil.copy2(DB_PATH, path)
        return path
    return path if os.path.exists(path) else None


def manual_backup():
    """Force a timestamped backup: backups/pharmacy-YYYYMMDD-HHMM.db"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BACKUP_DIR, f"pharmacy-{stamp}.db")
    if os.path.exists(DB_PATH):
        shutil.copy2(DB_PATH, path)
        return path
    return None


def list_backups():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    out = []
    for f in sorted(os.listdir(BACKUP_DIR)):
        if f.endswith(".db"):
            p = os.path.join(BACKUP_DIR, f)
            out.append({"name": f, "size": os.path.getsize(p), "time": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M:%S")})
    return out

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',
    full_name TEXT
);

CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact_person TEXT,
    phone TEXT,
    email TEXT,
    address TEXT,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS medicines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit TEXT DEFAULT 'unit',
    pack_size TEXT,
    reorder_level REAL DEFAULT 0,
    price REAL DEFAULT 0,
    purchase_price REAL DEFAULT 0,
    supplier_id INTEGER REFERENCES suppliers(id),
    barcode TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id),
    batch_ref TEXT,
    quantity REAL DEFAULT 0,
    initial_qty REAL DEFAULT 0,
    expiry_date TEXT,
    purchase_price REAL,
    location TEXT,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id),
    batch_id INTEGER REFERENCES batches(id),
    movement_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    balance REAL,
    ref_type TEXT,
    ref_id INTEGER,
    note TEXT,
    user_id INTEGER,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier_id INTEGER REFERENCES suppliers(id),
    purchase_date TEXT,
    invoice_no TEXT,
    total REAL DEFAULT 0,
    note TEXT,
    user_id INTEGER,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS purchase_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_id INTEGER NOT NULL REFERENCES purchases(id),
    medicine_id INTEGER NOT NULL,
    batch_ref TEXT,
    expiry_date TEXT,
    quantity REAL,
    unit_cost REAL,
    total REAL
);

CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_date TEXT,
    customer_name TEXT,
    discount REAL DEFAULT 0,
    total REAL DEFAULT 0,
    note TEXT,
    user_id INTEGER,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS sale_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id INTEGER NOT NULL REFERENCES sales(id),
    medicine_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    quantity REAL,
    unit_price REAL,
    total REAL
);

CREATE INDEX IF NOT EXISTS idx_batches_medicine ON batches(medicine_id);
CREATE INDEX IF NOT EXISTS idx_batches_expiry ON batches(expiry_date);
CREATE INDEX IF NOT EXISTS idx_movements_medicine ON stock_movements(medicine_id);
CREATE INDEX IF NOT EXISTS idx_movements_type ON stock_movements(movement_type);
CREATE INDEX IF NOT EXISTS idx_saleitems_batch ON sale_items(batch_id);
"""


def get_db():
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    # migration: add barcode column if it does not exist yet
    cols = [r[1] for r in conn.execute("PRAGMA table_info(medicines)").fetchall()]
    if "barcode" not in cols:
        conn.execute("ALTER TABLE medicines ADD COLUMN barcode TEXT")
    conn.execute(
        "INSERT OR IGNORE INTO users (username, password_hash, role, full_name) VALUES (?,?,?,?)",
        ("admin", hash_password("admin123"), "admin", "Administrator"),
    )
    conn.commit()
    conn.close()


def hash_password(password):
    import hashlib
    import secrets

    salt = secrets.token_hex(8)
    h = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${h}"


def verify_password(password, stored):
    import hashlib

    if not stored or "$" not in stored:
        return False
    salt, h = stored.split("$", 1)
    return hashlib.sha256((salt + password).encode()).hexdigest() == h


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def date_iso():
    return datetime.now().strftime("%Y-%m-%d")
