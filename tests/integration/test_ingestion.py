"""Integration tests: ingestion pipeline against real PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from job_tracker_api.api.dependencies import get_db_session, get_ingestion_service
from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyIngestionRunRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
)
from job_tracker_api.services.ingestion import IngestionService
from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD

pytestmark = pytest.mark.integration


class _StubFetcher:
    def __init__(self, items: tuple[IngestedJob, ...], *, full_enumeration: bool = False) -> None:
        self._items = items
        self._full_enumeration = full_enumeration

    @property
    def source(self) -> JobSource:
        return JobSource.REMOTE

    @property
    def full_enumeration(self) -> bool:
        return self._full_enumeration

    def fetch(self) -> tuple[IngestedJob, ...]:
        return self._items


def _item(url: str, external_id: str, *, remote: bool = True) -> IngestedJob:
    return IngestedJob(
        url=url,
        title="Backend Dev",
        company="Acme",
        location="Remote",
        external_id=external_id,
        remote=remote,
    )


@pytest.fixture
def stub_ingestion(integration_app: FastAPI) -> Iterator[None]:
    """Swap the real fetchers for a stub; persistence stays real."""
    items = (
        _item("https://remoteok.com/j/1", "ext-1"),
        _item("https://remoteok.com/j/2", "ext-2", remote=False),
    )

    def override(
        session: Annotated[Session, Depends(get_db_session)],
    ) -> IngestionService:
        return IngestionService(
            SqlAlchemyJobRepository(session),
            SqlAlchemyIngestionRunRepository(session),
            SqlAlchemyPortfolioRepository(session),
            {JobSource.REMOTE: _StubFetcher(items)},
        )

    integration_app.dependency_overrides[get_ingestion_service] = override
    yield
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
        assert run["inserted"] == 2

        second = integration_client.post(
            "/api/ingestion/runs", json={"source": "remote"}, headers=auth_headers
        )
        assert second.status_code == 201
        rerun = second.json()["runs"][0]
        assert rerun["inserted"] == 0
        assert rerun["updated"] == 2

        jobs = integration_client.get("/api/jobs", headers=auth_headers).json()
        assert jobs["total"] == 2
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
        # No stub override: real Gupy fetcher raises IngestionUnsupportedError.
        response = integration_client.post(
            "/api/ingestion/runs", json={"source": "gupy"}, headers=auth_headers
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
        # Item /1 is remote with unknown level -> remote check passes -> passed.
        # Item /2 is remote=False -> filtered_remote.
        jobs = integration_client.get("/api/jobs", headers=auth_headers).json()["jobs"]
        by_url = {j["url"]: j for j in jobs}
        assert by_url["https://remoteok.com/j/1"]["filterResult"] == "passed"
        assert by_url["https://remoteok.com/j/2"]["filterResult"] == "filtered_remote"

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
        assert response.json()["evaluated"] == 2
