"""Fixtures for Docker-backed PostgreSQL integration tests.

Isolation model: each xdist worker process gets its own ephemeral
PostgresContainer (session-scoped). Within a worker, every test runs inside an
outer transaction on a dedicated connection; the app's session factory is
rebound to that connection with ``join_transaction_mode="create_savepoint"``,
so each request commits a SAVEPOINT and the outer rollback restores a clean
database — real Postgres fidelity without per-test truncation.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from alembic import command
from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure.config import Settings
from scripts.db_utils import plain_postgres_url as _plain_postgres_url

ROOT = Path(__file__).resolve().parents[2]
TEST_API_KEY = "integration-api-key-0123456789abcdef012345"


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    if shutil.which("docker") is None:
        pytest.fail("Docker is required for integration tests but was not found on PATH")
    with PostgresContainer("postgres:16.16-alpine") as postgres:
        url = _plain_postgres_url(postgres.get_connection_url())
        previous = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        try:
            command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
            yield url
        finally:
            if previous is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previous


@pytest.fixture
def integration_settings(postgres_url: str) -> Settings:
    return Settings(
        database_url=SecretStr(postgres_url),
        api_key=SecretStr(TEST_API_KEY),
        environment="test",
        _env_file=None,
    )


@pytest.fixture
def integration_app(integration_settings: Settings) -> FastAPI:
    return create_app(integration_settings)


_DML_PREFIXES = ("SELECT", "INSERT", "UPDATE", "DELETE")


class QueryCounter:
    """Counts DML statements on a connection (N+1 tripwire).

    Transaction-control statements (BEGIN/COMMIT/SAVEPOINT/RELEASE) are
    ignored — they are request-lifecycle noise, not queries.
    """

    def __init__(self) -> None:
        self.count = 0

    def __call__(
        self,
        _conn: Connection,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        head = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
        if head in _DML_PREFIXES:
            self.count += 1


@pytest.fixture
def db_connection(integration_app: FastAPI) -> Iterator[tuple[Connection, QueryCounter]]:
    """Outer transaction + savepoint session factory for one test."""
    engine = integration_app.state.engine
    connection = engine.connect()
    outer = connection.begin()
    counter = QueryCounter()
    event.listen(connection, "before_cursor_execute", counter)
    integration_app.state.session_factory = sessionmaker(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        class_=Session,
    )
    try:
        yield connection, counter
    finally:
        event.remove(connection, "before_cursor_execute", counter)
        outer.rollback()
        connection.close()


@pytest.fixture
def integration_client(
    db_connection: tuple[Connection, QueryCounter], integration_app: FastAPI
) -> Iterator[TestClient]:
    with TestClient(integration_app) as client:
        yield client


@pytest.fixture
def query_counter(db_connection: tuple[Connection, QueryCounter]) -> QueryCounter:
    return db_connection[1]


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_API_KEY}"}
