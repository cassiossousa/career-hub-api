# ADR 0008: Docker + Render deployment and backup/restore operations

Status: Accepted
Date: 2025-01-01

## Context

The API deploys to Render (Docker web service + Render PostgreSQL 16) and
must keep working local Docker Compose dev plus operational backup/restore.

## Decision

- **Dockerfile:** `python:3.12-slim`, uv-managed locked install
  (`uv sync --locked --no-dev`), runs Uvicorn directly
  (`uvicorn job_tracker_api.main:app --workers $WEB_CONCURRENCY`).
- **Migrations:** Alembic owns schema changes. Render runs
  `alembic upgrade head` as `preDeployCommand`; Compose runs migrations
  before Uvicorn; native dev uses `uv run alembic upgrade head`.
- **render.yaml** blueprint declares the web service + PostgreSQL 16
  database; secrets (`DATABASE_URL`, `API_KEY`) are dashboard-managed, never
  committed.
- **Backup/restore:** `scripts/backup_prod_db.py` (pg_dump custom format +
  compression + `pg_restore --list` validation + retention pruning +
  optional destructive local sync) and `scripts/restore_prod_db.py`
  (dry-run by default, `--yes` required, validated restore with
  `--clean --if-exists --no-owner --no-privileges --exit-on-error`).
  Shared helpers live in `scripts/db_utils.py`; scripts run as
  `python -m scripts.<name>`.

## Rationale and prior art

- Docker/Render: deployment targets, not libraries — chosen for operational
  simplicity (managed Postgres, pre-deploy hooks, health checks).
- pg_dump/pg_restore: the official PostgreSQL backup tooling; custom format
  is compressed and selectively restorable.
- Running migrations as a pre-deploy step (not at app startup) keeps app
  boot fast and fails deploys before traffic shifts — the pattern used by
  most production FastAPI/SQLAlchemy shops.

## Consequences

- First deploy against an existing `messages` table requires the documented
  `alembic stamp`/drop decision (README) — never silent schema drift.
- Backup/restore behavior is preserved verbatim from the Flask era; only
  duplication was refactored.
