"""Integration tests: ingestion pipeline against real PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

import pytest
import sqlalchemy as sa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from job_tracker_api.api.dependencies import get_db_session, get_ingestion_service
from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobLevel, JobSource
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyIngestionRunRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
)
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


class _StubFetcher:
    def __init__(self, items: tuple[IngestedJob, ...], *, full_enumeration: bool = False) -> None:
        self.items = items
        self._full_enumeration = full_enumeration

    @property
    def source(self) -> JobSource:
        return JobSource.REMOTE

    @property
    def full_enumeration(self) -> bool:
        return self._full_enumeration

    def fetch(self) -> tuple[IngestedJob, ...]:
        return self.items


def _item(
    url: str,
    external_id: str,
    *,
    remote: bool = True,
    level: JobLevel | None = None,
) -> IngestedJob:
    return IngestedJob(
        url=url,
        title="Backend Dev",
        company="Acme",
        location="Remote",
        external_id=external_id,
        remote=remote,
        level=level,
    )


@pytest.fixture
def stub_ingestion(integration_app: FastAPI) -> Iterator[None]:
    """Swap the real fetchers for a stub; persistence stays real."""
    items = (
        _item("https://remoteok.com/j/1", "ext-1", level=JobLevel.MID),
        _item("https://remoteok.com/j/2", "ext-2", remote=False, level=JobLevel.MID),
        _item("https://remoteok.com/j/3", "ext-3"),
    )

    def override(
        session: Annotated[Session, Depends(get_db_session)],
    ) -> IngestionService:
        return IngestionService(
            IngestionDeps(
                jobs=SqlAlchemyJobRepository(session),
                runs=SqlAlchemyIngestionRunRepository(session),
                portfolio=SqlAlchemyPortfolioRepository(session),
                fetchers={JobSource.REMOTE: _StubFetcher(items)},
            )
        )

    integration_app.dependency_overrides[get_ingestion_service] = override
    yield
    integration_app.dependency_overrides.pop(get_ingestion_service, None)


@pytest.fixture
def enumeration_fetcher(integration_app: FastAPI) -> Iterator[_StubFetcher]:
    """Full-enumeration stub the test can re-arm between runs."""
    fetcher = _StubFetcher((), full_enumeration=True)

    def override(
        session: Annotated[Session, Depends(get_db_session)],
    ) -> IngestionService:
        return IngestionService(
            IngestionDeps(
                jobs=SqlAlchemyJobRepository(session),
                runs=SqlAlchemyIngestionRunRepository(session),
                portfolio=SqlAlchemyPortfolioRepository(session),
                fetchers={JobSource.REMOTE: fetcher},
            )
        )

    integration_app.dependency_overrides[get_ingestion_service] = override
    yield fetcher
    integration_app.dependency_overrides.pop(get_ingestion_service, None)


@pytest.fixture
def stale_fetcher(integration_app: FastAPI) -> Iterator[_StubFetcher]:
    """Partial-enumeration stub with a 1-day stale window the test can trip."""
    fetcher = _StubFetcher(())

    def override(
        session: Annotated[Session, Depends(get_db_session)],
    ) -> IngestionService:
        return IngestionService(
            IngestionDeps(
                jobs=SqlAlchemyJobRepository(session),
                runs=SqlAlchemyIngestionRunRepository(session),
                portfolio=SqlAlchemyPortfolioRepository(session),
                fetchers={JobSource.REMOTE: fetcher},
                stale_after_days=1,
            )
        )

    integration_app.dependency_overrides[get_ingestion_service] = override
    yield fetcher
    integration_app.dependency_overrides.pop(get_ingestion_service, None)


class TestIngestionPipeline:
    @pytest.mark.usefixtures("stub_ingestion")
    def test_run_persists_jobs_and_audits(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        query_counter.count = 0
        first = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert first.status_code == 201, first.text
        run = first.json()["runs"][0]
        assert run["status"] == "succeeded"
        assert run["inserted"] == 3

        second = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert second.status_code == 201
        rerun = second.json()["runs"][0]
        assert rerun["inserted"] == 0
        assert rerun["updated"] == 3

        jobs = integration_client.get("/api/jobs", headers=auth_headers).json()
        assert jobs["total"] == 3
        remote_job = next(j for j in jobs["jobs"] if j["url"].endswith("/1"))
        assert remote_job["source"] == "remote"
        assert remote_job["lastSeenAt"] is not None

        runs = integration_client.get("/api/ingestion/runs", headers=auth_headers).json()
        assert runs["total"] == 2
        assert {r["status"] for r in runs["runs"]} == {"succeeded"}

    def test_unsupported_source_records_failed_run(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        # No stub override: SINE Bahia has no public feed, so the real
        # fetcher raises IngestionUnsupportedError without any network I/O.
        response = integration_client.post(
            "/api/ingestion/runs", json={"source": "sine_bahia"}, headers=auth_headers
        )
        assert response.status_code == 201, response.text
        run = response.json()["runs"][0]
        assert run["status"] == "failed"
        assert run["error"]
        listing = integration_client.get("/api/ingestion/runs", headers=auth_headers).json()
        assert listing["total"] == 1

    @pytest.mark.usefixtures("stub_ingestion")
    def test_ingested_jobs_get_filter_result(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        # PORTFOLIO_PAYLOAD filters: levels mid/senior, remoteOnly=true.
        # Item /1 is mid + remote -> passed. Item /2 is mid but not remote
        # -> filtered_remote. Item /3 has unknown level -> fails closed on
        # the level whitelist -> filtered_level.
        jobs = integration_client.get("/api/jobs", headers=auth_headers).json()["jobs"]
        by_url = {j["url"]: j for j in jobs}
        assert by_url["https://remoteok.com/j/1"]["filterResult"] == "passed"
        assert by_url["https://remoteok.com/j/2"]["filterResult"] == "filtered_remote"
        assert by_url["https://remoteok.com/j/3"]["filterResult"] == "filtered_level"

    @pytest.mark.usefixtures("stub_ingestion")
    def test_reevaluate_endpoint_recomputes(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        response = integration_client.post(
            "/api/ingestion/reevaluate", json={}, headers=auth_headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["evaluated"] == 3

    def test_full_enumeration_closes_jobs_missing_from_listing(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        enumeration_fetcher: _StubFetcher,
    ) -> None:
        manual = create_job(integration_client, auth_headers)
        kept = _item("https://remoteok.com/j/keep", "ext-keep", level=JobLevel.MID)
        dropped = _item("https://remoteok.com/j/drop", "ext-drop", level=JobLevel.MID)

        enumeration_fetcher.items = (kept, dropped)
        first = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert first.status_code == 201, first.text
        assert first.json()["runs"][0]["inserted"] == 2

        enumeration_fetcher.items = (kept,)
        second = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert second.status_code == 201, second.text

        jobs = {
            j["url"]: j
            for j in integration_client.get("/api/jobs", headers=auth_headers).json()["jobs"]
        }
        assert jobs["https://remoteok.com/j/keep"]["closedAt"] is None
        assert jobs["https://remoteok.com/j/drop"]["closedAt"] is not None
        # Manual jobs carry no last_seen_at and must never be auto-closed.
        assert jobs[str(manual["url"])]["closedAt"] is None

    def test_stale_job_closes_after_successful_partial_run(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        db_connection: tuple[Connection, QueryCounter],
        stale_fetcher: _StubFetcher,
    ) -> None:
        stale_fetcher.items = (_item("https://remoteok.com/j/stale", "ext-stale"),)
        first = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert first.status_code == 201, first.text
        assert first.json()["runs"][0]["inserted"] == 1

        # Age the posting past the 1-day stale window, then re-run with an
        # empty partial listing: absence proves nothing, staleness does.
        connection = db_connection[0]
        connection.execute(sa.text("UPDATE jobs SET last_seen_at = now() - interval '2 days'"))
        stale_fetcher.items = ()
        second = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert second.status_code == 201, second.text

        jobs = integration_client.get("/api/jobs", headers=auth_headers).json()["jobs"]
        assert len(jobs) == 1
        assert jobs[0]["closedAt"] is not None
