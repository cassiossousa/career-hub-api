"""Startup migration runner: apply pending Alembic revisions, serialized.

``preDeployCommand`` and the Compose command already migrate, but any deploy
path that skips them leaves the API serving code against an unmigrated schema
(every route backed by a new table 500s). Running ``alembic upgrade head`` at
process start makes schema drift self-healing; a Postgres advisory lock
serializes concurrent migrators (uvicorn workers, apply/ingestion workers) so
exactly one runs the upgrade while the rest wait and then no-op.
"""

from __future__ import annotations

from alembic.command import upgrade
from alembic.config import Config
from sqlalchemy import text

from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.database import build_engine

# Arbitrary stable bigint shared by every migrator on this database.
MIGRATION_LOCK_KEY = 0x6A6F5F4D494752


def run_pending_migrations(settings: Settings) -> None:
    """Apply pending Alembic revisions; raise on failure (fail closed)."""
    engine = build_engine(settings)
    try:
        # AUTOCOMMIT keeps the session out of a transaction so the lock wait
        # is not killed by idle_in_transaction_session_timeout; statement_timeout
        # is lifted so a slow migration cannot abort the lock holder.
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text("SET statement_timeout = 0"))
            conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
            try:
                _upgrade_head(settings)
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
    finally:
        engine.dispose()


def _upgrade_head(settings: Settings) -> None:
    # env.py resolves the URL from config.attributes["database_url"] first and
    # falls back to the DATABASE_URL env var, so the validated Settings value
    # always wins — .env-only local runs migrate the same database the app
    # serves. A programmatic Config (no config_file_name) also keeps Alembic's
    # fileConfig from reconfiguring the app's logging.
    cfg = Config()
    cfg.set_main_option("script_location", "alembic")
    cfg.attributes["database_url"] = settings.sqlalchemy_url
    upgrade(cfg, "head")
