"""Unit tests for the startup migration runner."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from alembic.config import Config

from job_tracker_api.infrastructure import migrations
from job_tracker_api.infrastructure.config import Settings


class _FakeConnection:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def execution_options(self, **_kwargs: object) -> _FakeConnection:
        return self

    def execute(self, statement: object, params: object = None) -> None:
        self.statements.append(str(statement))

    def __enter__(self) -> _FakeConnection:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class _FakeEngine:
    def __init__(self) -> None:
        self.connection = _FakeConnection()
        self.disposed = False

    def connect(self) -> _FakeConnection:
        return self.connection

    def dispose(self) -> None:
        self.disposed = True


@contextmanager
def _patched(
    monkeypatch: pytest.MonkeyPatch, *, upgrade_error: Exception | None = None
) -> Iterator[tuple[_FakeEngine, list[tuple[Config, str]]]]:
    engine = _FakeEngine()
    calls: list[tuple[Config, str]] = []

    def fake_upgrade(cfg: Config, revision: str) -> None:
        calls.append((cfg, revision))
        if upgrade_error is not None:
            raise upgrade_error

    monkeypatch.setattr(migrations, "build_engine", lambda _settings: engine)
    monkeypatch.setattr(migrations, "upgrade", fake_upgrade)
    yield engine, calls


def test_run_pending_migrations_locks_upgrades_and_disposes(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _patched(monkeypatch) as (engine, calls):
        migrations.run_pending_migrations(settings)

    assert len(calls) == 1
    cfg, revision = calls[0]
    assert revision == "head"
    assert cfg.attributes["database_url"] == settings.sqlalchemy_url
    assert cfg.get_main_option("script_location") == "alembic"

    statements = engine.connection.statements
    lock_pos = next(i for i, s in enumerate(statements) if "pg_advisory_lock" in s)
    unlock_pos = next(i for i, s in enumerate(statements) if "pg_advisory_unlock" in s)
    assert lock_pos < unlock_pos
    assert engine.disposed is True


def test_run_pending_migrations_unlocks_and_reraises_on_failure(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = RuntimeError("migration failed")
    with (
        _patched(monkeypatch, upgrade_error=error) as (engine, _calls),
        pytest.raises(RuntimeError, match="migration failed"),
    ):
        migrations.run_pending_migrations(settings)

    statements = engine.connection.statements
    assert any("pg_advisory_unlock" in s for s in statements)
    assert engine.disposed is True
