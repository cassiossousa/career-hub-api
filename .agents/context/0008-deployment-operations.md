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
- **Migrations:** Alembic owns schema changes. Every app entrypoint
  (`main`, `apply_worker`, `ingestion_worker`) runs
  `run_pending_migrations` at startup — an advisory-locked
  `alembic upgrade head` subprocess, idempotent and fail-closed. Render's
  `preDeployCommand`, the Compose command, and native
  `uv run alembic upgrade head` remain as belt-and-suspenders.
  `/api/readyz` fails when `alembic_version` is missing or behind head.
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
- Running migrations at app startup (in addition to the pre-deploy step)
  was added after production served 500s on routes backed by unmigrated
  tables — a deploy path had skipped `preDeployCommand`. The advisory lock
  keeps multi-worker boots safe; `readyz`'s schema check makes any residual
  drift a failed health check instead of silent 500s. See ADR 0008 update.

## Consequences

- First deploy against an existing `messages` table requires the documented
  `alembic stamp`/drop decision (README) — never silent schema drift.
- Backup/restore behavior is preserved verbatim from the Flask era; only
  duplication was refactored.
