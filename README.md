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
- **Date-range reports**: filter the Movement ledger (by transaction date) and Expiry report (by expiry date) before exporting
- **Opening / Remaining stock**: Inventory shows every medicine's *Opening* (total originally received) and *Remaining* (current qty, updates automatically after each sale); the Stock report download includes both
- **Excel import (merge)**: import your `Final_medicine_stock.xlsx` anytime — new medicines/lots are added and existing quantities updated, while sales, purchases and suppliers are preserved. A backup is saved automatically before every import.

## Quick start (Linux/macOS)

```bash
pip install -r requirements.txt
python import_excel.py /path/to/Final_medicine_stock.xlsx   # load your stock
python app.py
# open http://localhost:5000  (login: admin / admin123)
```

## Quick start (Windows)

Double-click `run.bat`, open http://localhost:5000 (admin / admin123).

## Running on a tablet / phone (Termux)

The web UI is responsive and works great on a tablet. To run the server **directly on the tablet**, use [Termux](https://termux.dev) — an Android terminal app:

1. **Install Termux** from F-Droid (https://f-droid.org/en/packages/com.termux/) — the Play Store version is outdated and not recommended.
2. **Update packages and install Python + git**:
   ```bash
   pkg update -y && pkg upgrade -y
   pkg install -y python git
   ```
3. **Clone the project** (or copy the folder over):
   ```bash
   git clone https://github.com/parm2gill/Pharma_stock_by_Mr.Gill.git
   cd Pharma_stock_by_Mr.Gill
   ```
4. **Install Python dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
5. **Start the server**:
   ```bash
   python app.py
   ```
6. **Open the app** in the tablet's browser at `http://localhost:5000` (log in with `admin / admin123`).

Notes:
- **Grant storage access** if you want to read the Excel file from the tablet's files: `termux-setup-storage`, then put the file in `~/storage/downloads/` and run `python import_excel.py ~/storage/downloads/Final_medicine_stock.xlsx`.
- **Let other devices connect**: Termux must allow connections on the network. Run `python app.py` and check it binds to `0.0.0.0` (the app does by default), then open `http://<tablet_IP>:5000` from another device — find the tablet's IP with `ifconfig` (install `iproute2` if needed: `pkg install -y iproute2`).
- The camera **barcode scanner** works from the tablet's own browser when you open `http://localhost:5000`.
- Allow the tablet's battery optimisation to not kill Termux while the server runs (Settings → Apps → Termux → Battery → Unrestricted), otherwise the server stops when the screen locks.

### Using a PC as the server, tablet as a client

Alternatively, keep the server on your PC and just browse from the tablet:

1. Put the PC and tablet on the **same Wi-Fi**.
2. Find the PC's IP (Windows: `ipconfig` → `IPv4 Address`, e.g. `192.168.1.50`; Linux/macOS: `hostname -I`).
3. Start the server on the PC: `python app.py` (Windows: double-click `run.bat`).
4. On the tablet browser open `http://<PC_IP>:5000` and log in with `admin / admin123`.
5. If it doesn't connect, allow Python through the PC's firewall on port 5000.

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
│   ├── reports.py         # CSV/Excel exports + Excel import + Google Drive sync
│   ├── dashboard.py       # dashboard stats
│   ├── sales.py           # Quick Sell (FEFO sale creation)
│   └── gdrive.py          # Google Drive OAuth2 + backup upload/download
└── static/
    ├── index.html         # Vue 3 single-page app
    ├── app.js             # UI logic (all API calls)
    └── style.css          # dark theme
```

## Data model

- `medicines` — SKU, name, category, reorder level, prices
- `batches` — lot per medicine (batch_ref, quantity, initial_qty as opening, expiry, cost, location)
- `stock_movements` — the ledger: every in/out with running balance (opening / sale / adjustment)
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
| `/api/reports/<type>/csv` `/excel` | GET | stock, expiry, lowstock, movements (optional `?start=&end=`) |
| `/api/import` | POST | Upload Excel to merge stock (adds new + updates existing, auto-backup) |
| `/api/sync/status` | GET | Google Drive connection status |
| `/api/sync/connect` | POST | Start Google OAuth flow (opens browser) |
| `/api/sync/upload` | POST | Create backup + upload to Google Drive |
| `/api/sync/backups` | GET | List cloud backups on Google Drive |
| `/api/sync/download` | POST | Download + restore from a cloud backup |
| `/api/sync/delete` | POST | Delete a cloud backup |
| `/api/sync/disconnect` | POST | Remove stored Google token |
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

## Google Drive Backup Sync

Back up your pharmacy database to Google Drive for safekeeping. Uploads are manual
— click a button when you want to sync.

### First-time setup (one-time)

#### 1. Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com).
2. Click **Select a project** (top bar) > **New Project** > name it (e.g. "PharmaStock") > **Create**.
3. Make sure the new project is selected in the top bar.

#### 2. Enable Google Drive API

1. In the left menu, go to **APIs & Services > Library**.
2. Search for **Google Drive API**.
3. Click it > **Enable**.

#### 3. Configure OAuth Consent Screen

1. Go to **APIs & Services > OAuth consent screen**.
2. Select **External** user type > **Create**.
3. Fill in:
   - **App name**: `PharmaStock` (or anything you like)
   - **User support email**: your email
   - **Developer contact email**: your email
4. Click **Save and Continue**.
5. **Scopes** screen > click **Add or Remove Scopes** > search for `drive.file` > select `.../auth/drive.file` > **Update** > **Save and Continue**.
6. **Test users** screen > click **Add Users** > enter your Google email > **Add** > **Save and Continue**.
7. **Summary** > **Back to Dashboard**.

> **Important:** While the app is in "Testing" status, only test users can sign in.
> If you skip step 6, you'll get "Access blocked" errors.

#### 4. Create OAuth Credentials

1. Go to **APIs & Services > Credentials**.
2. Click **+ Create Credentials** > **OAuth client ID**.
3. Application type: **Desktop app**.
4. Name: `PharmaStock` (or anything).
5. Click **Create**.
6. Click **Download JSON** on the popup.
7. Rename the downloaded file to `credentials.json`.
8. Place it in the project root directory (`pharmacy-system-v2/credentials.json`).

#### 5. Install Python dependencies

```bash
pip install -r requirements.txt
```

The Google packages are: `google-api-python-client`, `google-auth-httplib2`, `google-auth-oauthlib`.

### Using Google Drive Sync

1. Start the app (`python app.py`) and log in as **admin**.
2. Go to the **Reports** page.
3. Scroll down to the **Google Drive Sync** section.
4. Click **Connect to Google Drive** — your browser opens Google sign-in.
5. Sign in and grant permission.
   - If you see *"PharmaStock has not completed the Google verification process"* >
     click **Advanced** (bottom left) > click **Go to PharmaStock (unsafe)**.
6. The app auto-detects the connection. You'll see your email and a green **Connected** badge.
7. Click **Upload Backup to Drive** — creates a fresh backup and uploads it to a
   `PharmaStock_Backups` folder on your Google Drive.

### What gets backed up

A full copy of `pharmacy.db` (your entire medicines, batches, sales, and stock movements).

### Restoring from a cloud backup

1. Go to Reports > Google Drive Sync > **Cloud Backups** table.
2. Click **Restore** next to the backup you want.
3. Confirm — the current database is saved as `pre_restore_*.db` before replacing.

### Disconnecting

Click **Disconnect** to remove the stored Google token. Cloud backups remain on Google Drive.

## Notes

- Default admin login: `admin` / `admin123` — change it after first use.
- Your original data (Excel + old system) is backed up in `/home/gill/backups_pharmacy/`.
