# job-tracker-api

API used by my personal portfolio and the job tracker app.

## Local setup

Requires Python 3.12+ and PostgreSQL.

### Docker Compose

```powershell
docker compose up --build
```

This starts the API on `http://localhost:8000` and a local PostgreSQL container with persistent data.

### Native Python

Create a PostgreSQL database, then set `DATABASE_URL` before starting the app:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://user:password@localhost:5432/job_tracker"
python app.py
```

The API will be available at `http://localhost:8000`.

## Render deployment

`render.yaml` defines:

- A free Docker web service named `job-tracker-api`
- A free Render Postgres database named `job-tracker-db`
- `DATABASE_URL` wired automatically via `fromDatabase`

Render free PostgreSQL databases are intended for temporary/non-production use and expire 30 days after creation.

## Production database backup/restore

Render's free PostgreSQL database expires after 30 days. Keep a local `pg_dump` backup before that happens.

Required env var (usually in a local `.env`, which is gitignored):

```powershell
$env:PROD_DATABASE_URL = "postgresql://user:password@host:5432/dbname?sslmode=require"
```

Use Render's **external** database URL for `PROD_DATABASE_URL`.

### Create a backup

```powershell
python scripts/backup_prod_db.py
```

This writes `backups/prod-<UTC timestamp>.dump`, validates it with `pg_restore --list`, and keeps the newest 30 dumps by default (`BACKUP_RETENTION` or `--retention`).

To also mirror the dump into a local Postgres database, set `LOCAL_DATABASE_URL` and run:

```powershell
python scripts/backup_prod_db.py --sync-local
```

Warning: `--sync-local` restores into `LOCAL_DATABASE_URL` with `--clean`, replacing matching objects in that database.

### Restore after Render Postgres expires

Create the replacement Render Postgres database, set `PROD_DATABASE_URL` to its external URL, then run:

```powershell
python scripts/restore_prod_db.py
python scripts/restore_prod_db.py --yes
```

The first command is a dry run. `--yes` performs `pg_restore --clean --if-exists`, which replaces the schema/data created by the app's startup migrations.

For cron on Linux/macOS:

```cron
15 3 * * * cd /path/to/job-tracker-api && /usr/bin/python3 scripts/backup_prod_db.py >> backups/backup.log 2>&1
```

## Endpoints

- `GET /api/health` - service health check
- `GET /api/messages` - list messages
- `POST /api/messages` - create a message with JSON fields `name` and `message`

Example:

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/health
Invoke-RestMethod -Uri http://localhost:8000/api/messages -Method Post -ContentType 'application/json' -Body '{"name":"Test","message":"Hello"}'
```

`DATABASE_URL` must be set for all environments. The app creates the `messages` table and seed rows on startup.
