# Thazlim Banu — Netflix-style portfolio (Flask + SQLite)

No MongoDB, no cloud account, no database server. Data lives in two local places:
- `instance/portfolio.db` (SQLite database, created automatically on first start)
- `uploads/` (profile/, projects/, journal/, certifications/, resume/)

## Run on Windows (VS Code terminal, PowerShell)
    python -m venv .venv
    .venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope Process Bypass
    python setup.py                   # installs dependencies, creates .env, asks for your My Space password
    python app.py
Open http://127.0.0.1:5000

## Run on macOS / Linux
    python3 -m venv .venv && source .venv/bin/activate
    python setup.py
    python app.py

Change the password later: `python setup.py --password` (restart the app afterwards).

## Access rules
- Recruiter / Interviewer: public, no password.
- My Space and every editing action: password login, server session (8 hours), CSRF token on all writes, 5 wrong attempts per 15 minutes per IP, password stored only as a hash in `.env`.

## Editing your site
My Space -> Admin: profile and links, resume PDF, avatars, projects (cover, screenshots, reorder, "Set as hero"), experience/skills/education as JSON lists. Journal entries (with optional image), tasks and goals are in My Space.
Placeholders in yellow are content you still need to fill in.

## Back up and restore
Stop the app, then copy these three things together: `instance/portfolio.db`, the `uploads/` folder, and `.env`.
    Windows:  Copy-Item -Recurse instance,uploads,.env D:\backup\portfolio-2026-11-11\
Restore: stop the app and copy them back into the project folder (same names). Keep `.env` private; do not share it or upload it to GitHub.

## Tests
`python test_api.py` — uses a temporary folder and never touches your real data.

## Deploying later
Use a host with a persistent disk, run `gunicorn app:app` (Linux), set `PRODUCTION=1`, and keep `instance/` and `uploads/` on that disk.
