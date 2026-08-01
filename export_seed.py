#!/usr/bin/env python3
"""Snapshot the current local database into seed/pharmacy_seed.db.

The seed file is committed to the repo and used on Vercel (or any serverless
deploy) to give fresh instances a copy of your live catalog. Re-run this
whenever you re-import stock or change data and want the preview refreshed:

    python3 export_seed.py
    git add seed/pharmacy_seed.db && git commit -m "refresh seed" && git push
"""
import os
import shutil
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "pharmacy.db")
DST = os.path.join(ROOT, "seed", "pharmacy_seed.db")


def main():
    if not os.path.exists(SRC):
        print(f"error: {SRC} not found")
        return 1
    os.makedirs(os.path.dirname(DST), exist_ok=True)
    shutil.copy2(SRC, DST)
    conn = sqlite3.connect(DST)
    meds = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
    lots = conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0]
    sales = conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
    conn.close()
    print(f"Wrote {DST}: {meds} medicines, {lots} lots, {sales} sales")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
