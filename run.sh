#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 -c "import flask, openpyxl" 2>/dev/null || pip install -r requirements.txt
# Import Excel only on first run (empty DB) so restarts never wipe your data
python3 - <<'PY'
import sqlite3, os
from backend.db import DB_PATH, init_db
if not os.path.exists(DB_PATH):
    init_db()
conn = sqlite3.connect(DB_PATH)
n = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
conn.close()
if n == 0 and os.path.exists("/home/gill/Final_medicine_stock.xlsx"):
    os.system("python3 import_excel.py /home/gill/Final_medicine_stock.xlsx")
PY
python3 app.py
