# Kacha Hisab – Streamlit Web Edition

## Deploy to Streamlit Community Cloud
1. Create a new GitHub repository.
2. Upload all files and folders from this ZIP to the repository root.
3. In Streamlit Community Cloud choose **New app**, select the repository, branch, and `app.py`.
4. Deploy.

## Database persistence (important)
- The included `kacha_hisab.db` is the existing SQLite database supplied with the desktop software. It is included to preserve the starting records.
- SQLite files on Streamlit Community Cloud are not a reliable permanent production database. Use a managed PostgreSQL database for live business data.
- Create a PostgreSQL database, then in Streamlit Cloud open **App settings → Secrets** and add:

```toml
DATABASE_URL = "postgresql+psycopg://USERNAME:PASSWORD@HOST:5432/DATABASE"
```

- Redeploy. The app will create its tables in PostgreSQL.
- To import the old SQLite data into PostgreSQL, open **Utilities → Restore / Import Existing SQLite Database**, upload the original `kacha_hisab.db`, and choose import. Verify party, invoice, and balance totals before normal use.
- Do not commit database passwords or production backups to GitHub.

## Important notes
- The old Tkinter desktop entry point is intentionally not used. Streamlit renders the web interface and does not import `tkinter`.
- This package includes the core modules: Dashboard, Party Master, Sale/Purchase Invoice, Return Note, Payments & Receipts, Party Ledger, Invoice Reports, and Utilities.
- The included initial SQLite file is a copy of the database provided with the uploaded RAR archive.
