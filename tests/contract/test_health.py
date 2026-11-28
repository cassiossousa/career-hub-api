"""Contract tests for /api/health (liveness) and /api/readyz (deep readiness)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure import database as db_infra
from job_tracker_api.infrastructure.config import Settings


class _FakeResult:
    def __init__(self, *, scalar: object = None, rows: tuple[str, ...] = ()) -> None:
        self._scalar = scalar
        self._rows = rows

    def scalar(self) -> object:
        return self._scalar

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[str]:
        return list(self._rows)


class _FakeSession:
    def __init__(self, *, fail: bool = False, revision: str | None = None) -> None:
        self._fail = fail
        self._revision = revision or db_infra.alembic_head_revision()

    def execute(self, statement: object) -> _FakeResult:
        if self._fail:
            raise RuntimeError("db down")
        text = str(statement)
        if "to_regclass" in text:
            return _FakeResult(scalar="alembic_version")
        if "version_num" in text:
            return _FakeResult(rows=(self._revision,))
        return _FakeResult()


@contextmanager
def _fake_factory(*, fail: bool = False, revision: str | None = None) -> Iterator[_FakeSession]:
    yield _FakeSession(fail=fail, revision=revision)


@pytest.fixture
def readyz_client(settings: Settings, request: pytest.FixtureRequest) -> Iterator[TestClient]:
    param = getattr(request, "param", None)
    fail = param is True
    revision = param if isinstance(param, str) else None
    app: FastAPI = create_app(settings)
    app.state.session_factory = lambda: _fake_factory(fail=fail, revision=revision)
    with TestClient(app) as test_client:
        yield test_client


def test_readyz_ok_when_db_up(readyz_client: TestClient) -> None:
    response = readyz_client.get("/api/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


@pytest.mark.parametrize("readyz_client", [True], indirect=True)
def test_readyz_503_when_db_down(readyz_client: TestClient) -> None:
    response = readyz_client.get("/api/readyz")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


@pytest.mark.parametrize("readyz_client", ["0001_initial_job_tracker"], indirect=True)
def test_readyz_503_when_schema_behind_head(readyz_client: TestClient) -> None:
    """A database stuck on an old revision must fail readiness, not serve 500s."""
    response = readyz_client.get("/api/readyz")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_readyz_is_public(readyz_client: TestClient) -> None:
    """Readiness must not require the API key (probes can't hold secrets)."""
    response = readyz_client.get("/api/readyz")
    assert response.status_code in (200, 503)
