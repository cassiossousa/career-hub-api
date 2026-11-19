"""Contract tests for /api/health (liveness) and /api/readyz (deep readiness)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure.config import Settings


class _FakeSession:
    def __init__(self, *, fail: bool = False) -> None:
        self._fail = fail

    def execute(self, statement: object) -> None:
        if self._fail:
            raise RuntimeError("db down")


@contextmanager
def _fake_factory(*, fail: bool = False) -> Iterator[_FakeSession]:
    yield _FakeSession(fail=fail)


@pytest.fixture
def readyz_client(settings: Settings, request: pytest.FixtureRequest) -> Iterator[TestClient]:
    fail = bool(getattr(request, "param", False))
    app: FastAPI = create_app(settings)
    app.state.session_factory = lambda: _fake_factory(fail=fail)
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


def test_readyz_is_public(readyz_client: TestClient) -> None:
    """Readiness must not require the API key (probes can't hold secrets)."""
    response = readyz_client.get("/api/readyz")
    assert response.status_code in (200, 503)
