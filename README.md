# Kacha Hisab — Streamlit Community Cloud

## Streamlit Cloud settings
- Main file path: `kacha_hisab.py` (or `app.py`; both are Streamlit entry files)
- Python version: choose **3.12** in the Advanced settings when creating the app.
- Use only this `requirements.txt`; remove extra dependency files such as `Pipfile`, `uv.lock`, or `environment.yml` if they exist in the repository and are not intentionally used.

## Update steps
1. Extract this ZIP.
2. Replace the repository-root files with these files. Do not upload the ZIP itself as the app source.
3. Confirm `requirements.txt`, `kacha_hisab.py`, `app.py`, and `.streamlit/config.toml` are in the repository root.
4. Commit the changes. Streamlit Community Cloud will reinstall dependencies when `requirements.txt` changes.
5. If the build still fails, open Manage app → Logs and copy the first `ERROR:` / `Could not find a version` / `ResolutionImpossible` lines. The public error screen alone does not reveal which package failed.

## PostgreSQL
For persistent multi-user data, set `DATABASE_URL` in Streamlit Cloud → App settings → Secrets:
`DATABASE_URL = "postgresql+psycopg://USERNAME:PASSWORD@HOST:5432/DATABASE"`

Import the supplied SQLite database from Utilities after PostgreSQL is configured. Verify party and balance totals before entering live records.
