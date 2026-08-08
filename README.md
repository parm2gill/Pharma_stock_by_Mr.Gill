# PharmaStock v2 — Pharmacy Management System

A modern, modular pharmacy inventory management system with Amazon/Flipkart-style
inventory tracking. Built on Flask (modular blueprints) + SQLite + Vue 3.

## What's new vs. the old system

- **Modular monolith**: code split into clean blueprints (inventory, stock, reports, dashboard, auth) instead of one big `app.py`
- **Lot/batch tracking**: every stock item is a lot with its own qty + expiry (your Excel A/B/C lots map directly)
- **Quick Sell**: one-tap counter sales — search a medicine, set qty, sell (FEFO: oldest expiry sold first); works from the sidebar or dashboard
- **Stock graph**: Stock & Lots page shows bar chart (units per category) and doughnut (safe / expiring / expired) that update with every search or filter
- **Reorder alerts**: set a reorder level per medicine → dashboard & alerts flag low stock
- **Expiry management**: color-coded expired / <30d / <60d / safe
- **Stock valuation**: total inventory value at cost, per lot
- **Role-based access**: admin vs cashier
- **Barcode scanner**: point the camera at a medicine barcode — in Inventory it adds stock or creates the medicine (industry-standard workflow)
- **Clickable dashboard**: every stat card jumps to the filtered view (low stock / expiring / expired / category)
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
│   ├── inventory.py       # medicines (SKU master), categories, batches
│   ├── stock.py           # lots view, alerts, valuation
│   ├── reports.py         # CSV/Excel exports + Excel import route
│   ├── dashboard.py       # dashboard stats
│   └── sales.py           # Quick Sell (FEFO sale creation)
└── static/
    ├── index.html         # Vue 3 single-page app
    ├── app.js             # UI logic (all API calls)
    └── style.css          # dark theme
```

## Data model

- `medicines` — SKU, name, category, reorder level, prices
- `batches` — lot per medicine (batch_ref, quantity, expiry, cost, location)
- `stock_movements` — the ledger: every in/out with running balance
- `users`

## API

| Endpoint | Methods | Purpose |
|---|---|---|
| `/api/login` `/api/logout` `/api/me` | POST/POST/GET | Auth (session cookie) |
| `/api/dashboard` `/api/daily` | GET | Stats, category stock, today's movements |
| `/api/medicines` | GET/POST | List/search/add medicines |
| `/api/medicines/<id>` | PUT/DELETE | Update/delete medicine |
| `/api/medicines/<id>/batches` | GET/POST | Lots of a medicine / add lot |
| `/api/stock/lots` | GET | All lots with filters (q, status) |
| `/api/stock/alerts` | GET | Low stock + expiring + expired |
| `/api/stock/valuation` | GET | Inventory value at cost |
| `/api/sales` | POST | Quick Sell — create a sale (FEFO allocation) |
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
