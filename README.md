# PharmaStock v2 — Pharmacy Management System

A modern, modular pharmacy management system with Amazon/Flipkart-style inventory
tracking. Built on Flask (modular blueprints) + SQLite + Vue 3.

## What's new vs. the old system

- **Modular monolith**: code split into clean blueprints (inventory, stock, purchases, sales, reports, dashboard, auth) instead of one big `app.py`
- **Lot/batch tracking**: every stock item is a lot with its own qty + expiry (your Excel A/B/C lots map directly)
- **Stock ledger**: every movement (opening, purchase, sale, write-off, adjustment) is recorded with running balance — full audit trail
- **FEFO selling**: sales automatically pick from the earliest-expiring lot first (essential for medicines)
- **Reorder alerts**: set a reorder level per medicine → dashboard & alerts flag low stock
- **Expiry management**: color-coded expired / <30d / <60d / safe, with one-click write-off
- **Purchases & suppliers**: record purchases (auto restocks lots), manage suppliers
- **Sales**: billing with FEFO, discount, invoice view, full reversibility
- **Stock valuation**: total inventory value at cost, per lot
- **Role-based access**: admin vs cashier
- **Barcode scanner**: point the camera at a medicine barcode — in Inventory it adds stock or creates the medicine, in Sales it drops the item straight into the bill (industry-standard workflow)
- **Clickable dashboard**: every stat card jumps to the filtered view (low stock / expiring / expired / category)
- **Manual lot picking on sales**: FEFO auto-pick by default, or choose a specific lot to sell from
- **Reports**: stock, expiry, low-stock, and movement ledger as CSV or Excel
- **Excel import**: reload any stock from your `Final_medicine_stock.xlsx` file anytime

## Quick start (Linux/macOS)

```bash
pip install -r requirements.txt
python import_excel.py /path/to/Final_medicine_stock.xlsx   # load your stock
python app.py
# open http://localhost:5000  (login: admin / admin123)
```

## Quick start (Windows)

Double-click `run.bat`, open http://localhost:5000 (admin / admin123).

## Project structure

```
pharmacy-system-v2/
├── app.py                 # entry point
├── requirements.txt
├── import_excel.py        # Excel -> DB importer (also /api/import)
├── export_seed.py         # snapshot DB -> seed/pharmacy_seed.db (for Vercel)
├── vercel.json            # Vercel Python build config
├── api/index.py           # Vercel WSGI handler
├── seed/pharmacy_seed.db  # committed DB snapshot used on Vercel
├── run.sh / run.bat       # launchers
├── pharmacy.db            # SQLite database (auto-created, gitignored)
├── backend/
│   ├── __init__.py        # create_app factory (registers all blueprints)
│   ├── db.py              # schema, connection, password hashing
│   ├── auth.py            # login, roles, user management
│   ├── inventory.py       # medicines (SKU master), categories, suppliers, batches
│   ├── stock.py           # lots view, ledger, adjust, write-off, alerts, valuation
│   ├── purchases.py       # purchase orders (restock lots), supplier linkage
│   ├── sales.py           # billing with FEFO lot allocation
│   ├── reports.py         # CSV/Excel exports + Excel import route
│   └── dashboard.py       # dashboard stats
└── static/
    ├── index.html         # Vue 3 single-page app
    ├── app.js             # UI logic (all API calls)
    └── style.css          # dark theme
```

## Data model

- `medicines` — SKU, name, category, reorder level, prices, supplier
- `batches` — lot per medicine (batch_ref, quantity, expiry, cost, location)
- `stock_movements` — the ledger: every in/out with running balance
- `purchases` / `purchase_items` — purchase orders
- `sales` / `sale_items` — sales with FEFO-allocated lots
- `suppliers`, `users`

## API

| Endpoint | Methods | Purpose |
|---|---|---|
| `/api/login` `/api/logout` `/api/me` | POST/POST/GET | Auth (session cookie) |
| `/api/dashboard` | GET | Stats, category stock, recent sales |
| `/api/medicines` | GET/POST | List/search/add medicines |
| `/api/medicines/<id>` | PUT/DELETE | Update/delete medicine |
| `/api/medicines/<id>/batches` | GET/POST | Lots of a medicine / add lot |
| `/api/stock/lots` | GET | All lots with filters (q, status) |
| `/api/stock/ledger` | GET | Movement ledger |
| `/api/stock/adjust` | POST | Stock count correction |
| `/api/stock/writeoff` | POST | Write off expired/damaged stock |
| `/api/stock/alerts` | GET | Low stock + expiring + expired |
| `/api/stock/valuation` | GET | Inventory value at cost |
| `/api/purchases` | GET/POST | Purchases / create purchase |
| `/api/purchases/<id>` | GET/DELETE | Detail / delete (reverses stock) |
| `/api/sales` | GET/POST | Sales / create sale (FEFO) |
| `/api/sales/<id>` | GET/DELETE | Detail / delete (returns stock) |
| `/api/suppliers` | GET/POST | Suppliers |
| `/api/suppliers/<id>` | PUT/DELETE | Update/delete supplier |
| `/api/reports/<type>/csv` `/excel` | GET | stock, expiry, lowstock, movements |
| `/api/import` | POST | Upload Excel to replace stock |
| `/api/users` | GET/POST | User management (admin) |

## Deploy to Vercel (preview / demo)

The app runs on Vercel as a Python serverless function. Data lives in `/tmp` and
is re-seeded from `seed/pharmacy_seed.db` on each cold start, so it's ephemeral —
perfect for letting a client preview the UI, not for real usage.

```bash
npm i -g vercel           # or: npx vercel
python export_seed.py     # refresh seed/pharmacy_seed.db from your local DB
vercel login
vercel                    # preview deploy
vercel --prod             # production deploy
```

- `api/index.py` is the WSGI handler (`vercel.json` routes everything to it).
- Re-run `export_seed.py` + commit + redeploy whenever you want the preview to
  show updated stock data.
- Files that must NOT be deployed are listed in `.vercelignore`.

## Notes

- Default admin login: `admin` / `admin123` — change it after first use.
- Your original data (Excel + old system) is backed up in `/home/gill/backups_pharmacy/`.
