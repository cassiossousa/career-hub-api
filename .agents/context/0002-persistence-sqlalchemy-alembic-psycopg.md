# ADR 0002: SQLAlchemy 2 ORM + Alembic migrations + psycopg 3 driver

Status: Accepted
Date: 2025-01-01

## Context

The old `app.py` executed `schema.sql` at startup — no migration history, no
constraints beyond what SQL happened to enforce, and raw SQL strings scattered
through handlers.

## Decision

- **SQLAlchemy 2.x** (`sqlalchemy`) declarative ORM with `Mapped`/`mapped_column`.
- **Alembic** owns all schema evolution; `alembic/env.py` reads only
  `DATABASE_URL` (never `API_KEY`) so migrations run in CI/pre-deploy.
- **psycopg 3** (`psycopg[binary]`) as the DBAPI driver, via the
  `postgresql+psycopg://` dialect. Render-style `postgres://` and
  `postgresql://` URLs are normalized in `infrastructure/config.py`.
- Engine: `pool_pre_ping=True`, `pool_size=5`, `max_overflow=10`,
  `pool_recycle=1800`; request-scoped sessions via
  `sessionmaker(expire_on_commit=False)`.

## Rationale and prior art

- SQLAlchemy is the most widely deployed Python SQL toolkit. Documented
  production users include **Reddit** (its creator Mike Bayer confirms Reddit
  built its data layer on SQLAlchemy), **Yelp** (engineering blog: "we're a
  Python shop … we use … SQLAlchemy"), **Dropbox**, **SurveyMonkey**, and
  **OpenStack**.
- Alembic is maintained by the same author (Mike Bayer) and is the standard
  migration companion for SQLAlchemy.
- psycopg 3 is the modern, maintained PostgreSQL driver for Python (the v3
  line replaced psycopg2 for new projects); it is the driver SQLAlchemy's
  `psycopg` dialect targets.

## Consequences

- ORM models live only in `infrastructure/models.py`; API schemas and domain
  types never leak persistence details (enforced by import-linter contracts).
- No seed rows in migrations — demo data was removed deliberately.
- Existing Render databases need `alembic stamp 0001_initial_job_tracker` (or a
  documented drop/recreate) before the first `upgrade head`; see README.
