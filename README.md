# Kacha Hisab — Streamlit Cloud deployment

## IMPORTANT: choose the correct main file
In Streamlit Community Cloud → App → Settings → General:
- Main file path: `kacha_hisab.py`
- Python version: `3.12` (if the setting is shown)

Both `kacha_hisab.py` and `app.py` are self-contained Streamlit entry files. Neither imports Tkinter.

## Deploy/update
1. Extract this ZIP on your computer.
2. Upload/replace ALL files and folders in the GitHub repository root (not inside an extra nested folder).
3. Ensure `kacha_hisab.py`, `app.py`, `requirements.txt`, `runtime.txt`, and `.streamlit/config.toml` are visible at the repository root.
4. In Streamlit Cloud, set Main file path to `kacha_hisab.py`.
5. Save settings, then Reboot the app. If it still shows a blank page, open Manage app → Logs and share the first red traceback.

## Database
The supplied `kacha_hisab.db` is included with the source database records. For permanent multi-user production use, configure a managed PostgreSQL database using Streamlit Cloud → App settings → Secrets:

```toml
DATABASE_URL = "postgresql+psycopg://USERNAME:PASSWORD@HOST:5432/DATABASE"
```

Then use Utilities → Restore / Import Existing SQLite Database to import the included `kacha_hisab.db`. Verify the party, invoice, and balance totals before entering live transactions. Never put database passwords in GitHub.

## Included web modules
Dashboard, Party Master, Sale/Purchase Invoice, Return Note, Payments & Receipts, Party Ledger, Invoice Reports, CSV/Excel exports, and SQLite backup/import.
