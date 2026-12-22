"""Regression: ``ingestion_worker`` forwards the full Settings to the service.

``ingestion_worker`` is a package-root module — outside the unit-test
layer mirror — so this lives in the integration tree even though it
needs no database: settings, the session factory, and the service
builder are all stubbed. Before the fix the worker passed only
``live_fetch``, silently dropping board/API-key config on the
compose/scheduled path.
"""

from __future__ import annotations

from contextlib import nullcontext

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session

from job_tracker_api import ingestion_worker
from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.config import MIN_API_KEY_LENGTH, Settings
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from tests.support.fakes import (
    FakeIngestionRunRepository,
    FakeJobRepository,
    FakePortfolioRepository,
)
from tests.support.ingestion_stubs import StubFetcher


class _FakeSession:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


def _settings() -> Settings:
    return Settings(
        database_url=SecretStr("postgres://u:p@h/db"),
        api_key=SecretStr("k" * MIN_API_KEY_LENGTH),
        _env_file=None,
        ingestion_greenhouse_boards="acme, initech",
        ingestion_lever_companies="globex",
        ingestion_google_jobs_api_key=SecretStr("serp-key"),
        ingestion_google_jobs_query="desenvolvedor",
        ingestion_google_jobs_location="São Paulo, Brazil",
        ingestion_google_jobs_gl="br",
    )


def test_run_once_forwards_settings_to_service_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings()
    session = _FakeSession()
    captured: dict[str, object] = {}

    def fake_build_ingestion_service(
        svc_session: Session, svc_settings: Settings
    ) -> IngestionService:
        captured["session"] = svc_session
        captured["settings"] = svc_settings
        return IngestionService(
            IngestionDeps(
                jobs=FakeJobRepository(),
                runs=FakeIngestionRunRepository(),
                portfolio=FakePortfolioRepository(),
                # run_all only visits registered fetchers, so register one
                # failing fetcher per ingestible source to keep one recorded
                # run (and one checkpoint commit) per source.
                fetchers={
                    source: StubFetcher(
                        source, error=IngestionUnsupportedError(f"{source.value}: stub")
                    )
                    for source in JobSource
                    if source not in {JobSource.MANUAL, JobSource.OTHER}
                },
            )
        )

    monkeypatch.setattr(ingestion_worker, "get_settings", lambda: settings)
    monkeypatch.setattr(
        ingestion_worker,
        "build_session_factory",
        lambda _settings_: (None, lambda: nullcontext(session)),
    )
    monkeypatch.setattr(ingestion_worker, "build_ingestion_service", fake_build_ingestion_service)

    failed = ingestion_worker.run_once()

    assert captured["settings"] is settings
    assert captured["session"] is session
    expected_runs = len([s for s in JobSource if s not in {JobSource.MANUAL, JobSource.OTHER}])
    assert failed == expected_runs
    # One commit per recorded run plus the final session.commit().
    assert session.commits == expected_runs + 1
