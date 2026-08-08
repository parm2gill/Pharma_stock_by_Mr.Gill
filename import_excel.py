#!/usr/bin/env python3
"""Import Final_medicine_stock.xlsx into the pharmacy-system-v2 database.

Sheet layout (varies slightly per sheet):
  Row 0: headers   e.g. ['S.No','NAME OF DRUG','OPENING STOCKS','','','DATE OF EXPIRY','','']
  Row 1: batch letters  e.g. ['','','A','B','C','A','B','C']
  Row 2+: data rows

Each medicine has 1-4 lots (A/B/C/D), each with a qty and a matching expiry date.
The importer turns each lot into a `batches` row and records an "opening" ledger entry.

The exported report format (Name, Category, SKU, Batch, Qty, Expiry, ...) is also
accepted, so a report downloaded from the Reports page can be edited and re-imported.

SAFETY: the whole workbook is parsed and validated BEFORE any rows are deleted, so a
wrong/mismatched file can never wipe existing data. If nothing importable is found,
a ValueError is raised and the database is left untouched.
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


def _parse_stock_sheet(sheet_name, rows):
    """Original Final_medicine_stock.xlsx format -> list of medicine dicts."""
    if len(rows) < 3:
        return []
    header, subheader = rows[0], rows[1]
    name_col = find_col(header, "NAME")
    qty_start = find_col(header, "OPENING")
    exp_start = find_col(header, "EXPIRY")
    if name_col is None or qty_start is None:
        raise ValueError(f"{sheet_name}: expected 'NAME OF DRUG' and 'OPENING STOCKS' headers")
    qty_count = (exp_start - qty_start) if exp_start is not None else count_letters(subheader, qty_start)
    slug = CATEGORY_SLUG.get(sheet_name, "MED")
    meds = []
    seq = 0
    for row in rows[2:]:
        name = row[name_col] if name_col < len(row) else None
        if name is None:
            continue
        name = re.sub(r"\s+", " ", str(name).strip())
        if not name:
            continue
        seq += 1
        qty_values = [to_number(row[qty_start + i]) if qty_start + i < len(row) else 0 for i in range(qty_count)]
        exp_values = [to_date(row[exp_start + i]) if exp_start is not None and exp_start + i < len(row) else None for i in range(qty_count)]
        letters = [subheader[qty_start + i] if qty_start + i < len(subheader) else None for i in range(qty_count)]
        letters = [str(l).strip().upper() if l else chr(65 + i) for i, l in enumerate(letters)]
        lots = []
        for i in range(qty_count):
            qty = qty_values[i]
            exp = exp_values[i] if i < len(exp_values) else None
            if qty <= 0 and exp is None:
                continue
            lots.append({"batch": letters[i], "qty": max(qty, 0), "exp": exp})
        meds.append({"name": name, "category": sheet_name.strip(), "slug": slug, "sku_seq": seq, "lots": lots})
    return meds


def _parse_report_sheet(sheet_name, rows):
    """Exported report format (Name, Category, SKU, Batch, Qty, Expiry, ...) -> list of medicine dicts."""
    if len(rows) < 2:
        return []
    header = [str(h).strip().lower() if h is not None else "" for h in rows[0]]

    def idx(*keys):
        for i, h in enumerate(header):
            if any(k in h for k in keys):
                return i
        return None

    name_i = idx("name")
    qty_i = idx("qty", "stock")
    batch_i = idx("batch")
    exp_i = idx("expiry")
    cat_i = idx("category")
    sku_i = idx("sku")
    if name_i is None or qty_i is None or batch_i is None or exp_i is None:
        raise ValueError(f"{sheet_name}: not a recognised stock file (need Name, Qty, Batch and Expiry columns)")
    meds_by_key = {}
    for row in rows[1:]:
        def g(i):
            return row[i] if i is not None and i < len(row) else None

        name = g(name_i)
        if name is None or not str(name).strip():
            continue
        name = re.sub(r"\s+", " ", str(name).strip())
        qty = to_number(g(qty_i))
        exp = to_date(g(exp_i))
        batch = str(g(batch_i)).strip() if g(batch_i) is not None else ""
        cat = str(g(cat_i)).strip() if g(cat_i) is not None else "MISCELLANEOUS"
        sku = str(g(sku_i)).strip() if g(sku_i) is not None else ""
        key = (cat, name)
        m = meds_by_key.get(key)
        if m is None:
            m = {"name": name, "category": cat, "slug": "IMP", "sku_seq": 0, "sku": sku, "lots": []}
            meds_by_key[key] = m
        m["lots"].append({"batch": batch or "A", "qty": qty, "exp": exp})
    return list(meds_by_key.values())


def _med_key(category, name):
    """Normalise a medicine's (category, name) for matching existing records."""
    return (
        re.sub(r"\s+", " ", str(category or "").strip().lower()),
        re.sub(r"\s+", " ", str(name or "").strip().lower()),
    )


def run_import(excel_path, conn):
    """Merge a stock Excel workbook into an open sqlite3 connection.

    The whole file is parsed and validated FIRST; nothing is written until at
    least one medicine has been parsed successfully. This import ADDS new
    medicines/batches and UPDATES quantities of existing ones — it never deletes
    existing data, so sales, purchases and suppliers are preserved.

    Returns a dict: {added, lots, updated, updated_lots, skipped}.
    Raises ValueError on unimportable files.
    """
    wb = load_workbook(excel_path, read_only=True, data_only=True)
    parsed = []
    skipped = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        try:
            if find_col(rows[0], "OPENING") is not None:
                meds = _parse_stock_sheet(sheet_name, rows)
            elif find_col(rows[0], "EXPIRY") is not None and (
                find_col(rows[0], "QTY") is not None or find_col(rows[0], "STOCK") is not None
            ):
                meds = _parse_report_sheet(sheet_name, rows)
            else:
                skipped.append(f"{sheet_name}: no OPENING/QTY+EXPIRY headers")
                continue
        except ValueError as e:
            skipped.append(str(e))
            continue
        parsed.append({"sheet": sheet_name, "meds": meds})

    total_meds = sum(len(p["meds"]) for p in parsed)
    if total_meds == 0:
        raise ValueError(
            "No importable data found. The file needs 'NAME OF DRUG' / 'OPENING STOCKS' headers "
            "(Final_medicine_stock.xlsx format) or an exported report with Name / Qty / Expiry columns. "
            "Nothing was changed."
        )

    cur = conn.cursor()

    # Existing medicines (matched by category + name) and used SKUs.
    cur.execute("SELECT id, sku, name, category FROM medicines")
    existing = {}
    used_skus = set()
    for med_id, sku, name, category in cur.fetchall():
        if sku:
            used_skus.add(sku)
        existing.setdefault(_med_key(category, name), med_id)

    # Existing batches per medicine (matched by batch_ref + expiry).
    cur.execute("SELECT id, medicine_id, batch_ref, expiry_date FROM batches")
    batch_by = {}
    for bid, med_id, batch_ref, expiry_date in cur.fetchall():
        batch_by[(med_id, (batch_ref or "").strip().upper(), expiry_date or "")] = bid

    added = 0
    updated = 0
    total_lots = 0
    lot_updated = 0

    for p in parsed:
        sheet_name = p["sheet"]
        for m in p["meds"]:
            key = _med_key(m["category"], m["name"])
            med_id = existing.get(key)

            if med_id is None:
                sku = (m.get("sku") or "").strip()
                if not sku or sku in used_skus:
                    base = f"{m['slug']}-{m['sku_seq']:03d}"
                    sku = base
                    n = 1
                    while sku in used_skus:
                        sku = f"{base}-{n}"
                        n += 1
                used_skus.add(sku)
                cur.execute(
                    "INSERT INTO medicines (sku, name, category, unit, reorder_level, price, purchase_price) "
                    "VALUES (?,?,?,?,?,0,0)",
                    (sku, m["name"], m["category"], "unit", 10),
                )
                med_id = cur.lastrowid
                existing[key] = med_id
                added += 1
            else:
                # Update details but keep existing SKU, prices and supplier.
                cur.execute(
                    "UPDATE medicines SET name=?, category=?, reorder_level=? WHERE id=?",
                    (m["name"], m["category"], 10, med_id),
                )
                updated += 1

            for lot in m["lots"]:
                bkey = (med_id, (lot["batch"] or "").strip().upper(), lot["exp"] or "")
                bid = batch_by.get(bkey)

                if bid is not None:
                    cur.execute("SELECT quantity FROM batches WHERE id=?", (bid,))
                    row = cur.fetchone()
                    old_qty = float(row[0]) if row and row[0] is not None else 0
                    new_qty = float(lot["qty"])
                    cur.execute("UPDATE batches SET quantity=?, expiry_date=? WHERE id=?", (new_qty, lot["exp"], bid))
                    if abs(new_qty - old_qty) > 0.001:
                        cur.execute(
                            "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note) "
                            "VALUES (?,?,?,?,?,?,?)",
                            (med_id, bid, "adjustment", new_qty - old_qty, new_qty, "import",
                             f"Stock updated from {sheet_name} sheet"),
                        )
                        lot_updated += 1
                else:
                    cur.execute(
                        "INSERT INTO batches (medicine_id, batch_ref, quantity, initial_qty, expiry_date) "
                        "VALUES (?,?,?,?,?)",
                        (med_id, lot["batch"], lot["qty"], lot["qty"], lot["exp"]),
                    )
                    bid = cur.lastrowid
                    batch_by[bkey] = bid
                    total_lots += 1
                    cur.execute(
                        "INSERT INTO stock_movements (medicine_id, batch_id, movement_type, quantity, balance, ref_type, note) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (med_id, bid, "opening", lot["qty"], lot["qty"], "import", f"Opening stock from {sheet_name} sheet"),
                    )

    conn.commit()
    return {"added": added, "lots": total_lots, "updated": updated, "updated_lots": lot_updated, "skipped": skipped}


def main():
    backend_db.init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        result = run_import(EXCEL_PATH, conn)
    except ValueError as e:
        print(f"ERROR: {e}")
        sys.exit(1)
    conn.close()

    print(
        f"Import complete: {result['added']} new medicines, {result['lots']} new lots, "
        f"{result['updated']} medicines updated, {result['updated_lots']} lots updated"
    )
    if result["skipped"]:
        print("Skipped sheets:", result["skipped"])


if __name__ == "__main__":
    main()
