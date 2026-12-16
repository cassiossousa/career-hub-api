---
name: migration-safety
description: Safety checklist for Alembic migrations, deploy ordering, and backup/restore operations on the production PostgreSQL database.
---

# Migration Safety

- Never mutate schema at application startup. Schema changes ship only as Alembic revisions under `alembic/versions/`; `alembic upgrade head` runs via the deploy `preDeployCommand` (Render) or an explicit ops step, never inside request handling.
- Every migration needs a working `downgrade()`. Test upgrade AND downgrade against a scratch database before merging.
- Keep `alembic/env.py` target metadata in sync with `src/job_tracker_api/infrastructure/models.py`; the AST architecture check and import-linter enforce the boundary, not you.
- Destructive changes (drop column/table, type narrowing, NOT NULL on existing data) require a multi-step expand/contract migration across deploys — never a single in-place rewrite.
- Backups: `scripts/backup_prod_db.py` dumps via `pg_dump` using env config from `scripts/db_utils.py`; restores go through `scripts/restore_prod_db.py`. Both read the same `DATABASE_URL`-style env vars — do not fork per-script config.
- Before any migration touching existing data, take a backup and record the restore command in the PR description.
