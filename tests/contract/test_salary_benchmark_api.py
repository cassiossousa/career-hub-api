"""Contract tests for the salary-benchmark endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource, SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.infrastructure.config import Settings
from tests.conftest import TEST_API_KEY
from tests.contract.api_wiring import ContractFakes, wire_contract_services
from tests.support.fakes.builders import job

HEADERS = {"Authorization": f"Bearer {TEST_API_KEY}"}
NOW = datetime.now(UTC)


@pytest.fixture
def wired(settings: Settings) -> Iterator[tuple[TestClient, ContractFakes]]:
    app: FastAPI = create_app(settings)
    fakes = wire_contract_services(app)
    with TestClient(app) as client:
        yield client, fakes
    app.dependency_overrides.clear()


def _peer(job_id: int, low: int, high: int) -> Job:
    return replace(
        job(job_id),
        salary_min=low,
        salary_max=high,
        currency="BRL",
        salary_period=SalaryPeriod.MONTHLY,
        area=JobArea.BACKEND,
        level=JobLevel.JUNIOR,
        location="Salvador, BA",
        source=JobSource.GREENHOUSE,
        posted_at=NOW,
    )


class TestJobSalaryBenchmark:
    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/jobs/1/salary-benchmark").status_code == 401

    def test_missing_job_404(self, api_client: TestClient) -> None:
        response = api_client.get("/api/jobs/999/salary-benchmark", headers=HEADERS)
        assert response.status_code == 404

    def test_empty_sample_shape(self, api_client: TestClient) -> None:
        response = api_client.get("/api/jobs/1/salary-benchmark", headers=HEADERS)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["confidenceTier"] == "none"
        assert body["stats"] is None
        assert body["suggestedMid"] is None
        assert body["jobId"] == 1
        assert body["suggestedCurrency"] == "BRL"
        assert body["suggestedPeriod"] == "monthly"

    def test_with_peers(self, wired: tuple[TestClient, ContractFakes]) -> None:
        client, fakes = wired
        fakes.jobs.jobs.extend(_peer(i, 1000 * i, 1000 * i) for i in range(2, 12))
        response = client.get("/api/jobs/1/salary-benchmark", headers=HEADERS)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["confidenceTier"] == "high"
        stats = body["stats"]
        assert stats["sampleSize"] == 10
        assert stats["currency"] == "BRL"
        assert stats["period"] == "monthly"
        assert stats["p25Min"] < stats["p50Mid"] < stats["p75Max"]
        assert stats["sources"] == [{"source": "greenhouse", "count": 10}]
        assert body["suggestedMid"] == stats["p50Mid"]

    def test_period_and_currency_params(self, wired: tuple[TestClient, ContractFakes]) -> None:
        client, fakes = wired
        fakes.jobs.jobs.append(_peer(2, 1000, 3000))
        response = client.get(
            "/api/jobs/1/salary-benchmark?period=annual&currency=BRL", headers=HEADERS
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["suggestedPeriod"] == "annual"
        assert body["stats"]["period"] == "annual"
        # monthly mid 2000 -> annual 24000
        assert body["stats"]["p50Mid"] == 24000


class TestApplicationSalaryBenchmark:
    def test_resolves_application(self, wired: tuple[TestClient, ContractFakes]) -> None:
        client, fakes = wired
        fakes.jobs.jobs.append(_peer(2, 1000, 3000))
        created = client.post("/api/applications", json={"jobId": 1}, headers=HEADERS)
        assert created.status_code == 201, created.text
        app_id = created.json()["id"]
        response = client.get(f"/api/applications/{app_id}/salary-benchmark", headers=HEADERS)
        assert response.status_code == 200, response.text
        assert response.json()["jobId"] == 1
        assert response.json()["stats"]["sampleSize"] == 1

    def test_missing_application_404(self, api_client: TestClient) -> None:
        response = api_client.get("/api/applications/999/salary-benchmark", headers=HEADERS)
        assert response.status_code == 404
