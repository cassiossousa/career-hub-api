"""SQLAlchemy engine/session construction."""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from job_tracker_api.infrastructure.config import Settings

# Pool sizing + statement timeouts rationale: docs/adr/0009-toolkit-evidence-matrix.md


class Base(DeclarativeBase):
    """Declarative base for ORM models."""


DbSession = Session
SessionFactory = sessionmaker[Session]


def _pg_options(settings: Settings) -> str:
    return (
        f"-c statement_timeout={settings.db_statement_timeout_ms} "
        f"-c idle_in_transaction_session_timeout={settings.db_idle_in_transaction_timeout_ms}"
    )


def build_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.sqlalchemy_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=1800,
        connect_args={
            "options": _pg_options(settings),
            "connect_timeout": settings.db_connect_timeout_seconds,
            # libpq TCP user timeout: abort stalled reads on *established*
            # connections too (docker pause / network partition), which
            # connect_timeout and server-side statement_timeout cannot see.
            "tcp_user_timeout": settings.db_connect_timeout_seconds * 1000,
        },
    )


def build_session_factory(settings: Settings) -> tuple[Engine, SessionFactory]:
    engine = build_engine(settings)
    return engine, sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def assert_database_ready(factory: SessionFactory) -> None:
    """Raise if `SELECT 1` cannot complete (readiness probe for /api/readyz)."""
    with factory() as session:
        session.execute(text("SELECT 1"))
