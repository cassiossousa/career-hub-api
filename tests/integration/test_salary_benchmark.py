"""Integration tests: salary-benchmark endpoints against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.payloads import create_job

pytestmark = pytest.mark.integration


def _peer(client: TestClient, headers: dict[str, str], i: int, low: int, high: int) -> None:
    create_job(
        client,
        headers,
        url=f"https://gupy.io/job/peer-{i}",
        externalId=f"peer-{i}",
        salaryMin=low,
        salaryMax=high,
        currency="BRL",
        salaryPeriod="monthly",
    )


class TestSalaryBenchmarkEndpoints:
    def test_empty_sample_returns_honest_none(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        response = integration_client.get(
            f"/api/jobs/{job['id']}/salary-benchmark", headers=auth_headers
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["confidenceTier"] == "none"
        assert body["stats"] is None
        assert body["suggestedMid"] is None
        assert body["suggestedPeriod"] == "monthly"
        assert body["suggestedCurrency"] == "BRL"

    def test_peers_produce_percentiles(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        target = create_job(integration_client, auth_headers)
        for i, mid in enumerate((4000, 5000, 6000, 7000, 8000), start=1):
            _peer(integration_client, auth_headers, i, mid - 500, mid + 500)
        response = integration_client.get(
            f"/api/jobs/{target['id']}/salary-benchmark", headers=auth_headers
        )
        assert response.status_code == 200, response.text
        body = response.json()
        stats = body["stats"]
        assert stats is not None
        assert stats["sampleSize"] == 5
        assert stats["currency"] == "BRL"
        assert stats["period"] == "monthly"
        assert stats["p25Min"] <= stats["p50Mid"] <= stats["p75Max"]
        assert body["confidenceTier"] == "medium"
        assert body["suggestedMid"] == stats["p50Mid"]
        assert stats["sources"]

    def test_period_param_converts_units(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        target = create_job(integration_client, auth_headers)
        _peer(integration_client, auth_headers, 1, 5000, 7000)
        response = integration_client.get(
            f"/api/jobs/{target['id']}/salary-benchmark?period=annual",
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        # monthly mid 6000 -> annual 72000
        assert body["suggestedPeriod"] == "annual"
        assert body["stats"]["p50Mid"] == 72000

    def test_application_endpoint_resolves_job(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        created = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        app_id = created.json()["id"]
        _peer(integration_client, auth_headers, 1, 4000, 6000)
        response = integration_client.get(
            f"/api/applications/{app_id}/salary-benchmark", headers=auth_headers
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["jobId"] == job["id"]
        assert body["stats"]["sampleSize"] == 1
        assert body["confidenceTier"] == "low"

    def test_missing_job_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = integration_client.get("/api/jobs/999999/salary-benchmark", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
