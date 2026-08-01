#!/usr/bin/env python3
"""Import Final_medicine_stock.xlsx into the pharmacy-system-v2 database.

Sheet layout (varies slightly per sheet):
  Row 0: headers   e.g. ['S.No','NAME OF DRUG','OPENING STOCKS','','','DATE OF EXPIRY','','']
  Row 1: batch letters  e.g. ['','','A','B','C','A','B','C']
  Row 2+: data rows

Each medicine has 1-4 lots (A/B/C/D), each with a qty and a matching expiry date.
The importer turns each lot into a `batches` row and records an "opening" ledger entry.
"""
import re
import sqlite3
import sys
from datetime import datetime

from openpyxl import load_workbook

import backend.db as backend_db

EXCEL_PATH = sys.argv[1] if len(sys.argv) > 1 else "/home/gill/Final_medicine_stock.xlsx"
DB_PATH = backend_db.DB_PATH

CATEGORY_SLUG = {
    "TABLETS": "TAB",
    "SYRUP ": "SYR",
    "INJECTION ": "INJ",
    "DROPS": "DRP",
    "OINTM LOTION ": "OIN",
    "FLUIDS ": "FLU",
    "MISCELLANEOUS": "MIS",
    "COVID ": "COV",
    "POISON": "POI",
}


def to_date(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def to_number(v):
    if v is None:
        return 0
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"[-+]?\d*\.?\d+", str(v))
    return float(m.group()) if m else 0


def find_col(row, keyword):
    for i, v in enumerate(row):
        if v is not None and keyword.lower() in str(v).lower():
            return i
    return None


def count_letters(row, start):
    n = 0
    for v in row[start:]:
        if v is not None and str(v).strip().upper() in ("A", "B", "C", "D"):
            n += 1
        else:
            break
    return max(n, 1)


def run_import(excel_path, conn):
    """Import a stock Excel workbook into an open sqlite3 connection. Returns (medicines, lots)."""
    wb = load_workbook(excel_path, read_only=True, data_only=True)
    cur = conn.cursor()

    cur.execute("DELETE FROM stock_movements")
    cur.execute("DELETE FROM sale_items")
    cur.execute("DELETE FROM purchases")
    cur.execute("DELETE FROM purchase_items")
    cur.execute("DELETE FROM sales")
    cur.execute("DELETE FROM batches")
    cur.execute("DELETE FROM medicines")
    cur.execute("DELETE FROM suppliers")

    total_meds = 0
    total_lots = 0
    skipped = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) < 3:
            continue
        header = rows[0]
        subheader = rows[1]

        name_col = find_col(header, "NAME")
        qty_start = find_col(header, "OPENING")
        exp_start = find_col(header, "EXPIRY")
        if name_col is None:
            skipped.append(f"{sheet_name}: no NAME header")
            continue
        if qty_start is None:
            skipped.append(f"{sheet_name}: no OPENING header")
            continue

        qty_count = (exp_start - qty_start) if exp_start is not None else count_letters(subheader, qty_start)
        exp_count = count_letters(subheader, exp_start) if exp_start is not None else 0
        slug = CATEGORY_SLUG.get(sheet_name, "MED")
        seq = 0

        for row in rows[2:]:
            name = row[name_col]
            if name is None:
                continue
            name = re.sub(r"\s+", " ", str(name).strip())
            if not name:
                continue
            name = name.strip()
            seq += 1
            sku = f"{slug}-{seq:03d}"
            cur.execute(
                "INSERT INTO medicines (sku, name, category, unit, reorder_level, price, purchase_price) "
                "VALUES (?,?,?,?,?,0,0)",
                (sku, name, sheet_name.strip(), "unit", 10),
            )
            med_id = cur.lastrowid
            total_meds += 1

            qty_values = [to_number(row[qty_start + i]) if qty_start + i < len(row) else 0 for i in range(qty_count)]
            exp_values = [to_date(row[exp_start + i]) if exp_start is not None and exp_start + i < len(row) else None for i in range(qty_count)]
            letters = [subheader[qty_start + i] for i in range(qty_count)]
            letters = [str(l).strip().upper() if l else chr(65 + i) for i, l in enumerate(letters)]

            for i in range(qty_count):
                qty = qty_values[i]
                exp = exp_values[i] if i < len(exp_values) else None
                if qty <= 0 and exp is None:
                    continue
                if qty <= 0:
                    qty = 0
                cur.execute(
                    "INSERT INTO batches (medicine_id, batch_ref, quantity, initial_qty, expiry_date) "
                    "VALUES (?,?,?,?,?)",
                    (med_id, letters[i], qty, qty, exp),
                )
                bid = cur.lastrowid
                total_lots += 1
                cur.execute(
                    "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (med_id, bid, "opening", qty, qty, "import", f"Opening stock from {sheet_name.strip()} sheet"),
                )

    conn.commit()
    return total_meds, total_lots, skipped


def main():
    backend_db.init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    total_meds, total_lots, skipped = run_import(EXCEL_PATH, conn)
    conn.close()

    print(f"Imported {total_meds} medicines, {total_lots} lots from {EXCEL_PATH}")
    if skipped:
        print("Skipped sheets:", skipped)


if __name__ == "__main__":
    main()
