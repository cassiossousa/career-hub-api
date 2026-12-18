"""Integration tests: runtime match endpoints against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import (
    JOB_PAYLOAD,
    PORTFOLIO_PAYLOAD,
    RESUME_PAYLOAD,
    create_job,
)

pytestmark = pytest.mark.integration


def _seed(
    client: TestClient, headers: dict[str, str]
) -> tuple[dict[str, object], dict[str, object]]:
    put = client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=headers)
    assert put.status_code == 200
    job = create_job(client, headers)
    created = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    assert created.status_code == 201, created.text
    app = created.json()
    return job, app


class TestMatchEndpoints:
    def test_match_job_against_portfolio(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        job, _ = _seed(integration_client, auth_headers)
        query_counter.count = 0
        response = integration_client.get(f"/api/jobs/{job['id']}/match", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["algorithm"] == "hybrid"
        assert body["baseline"]["kind"] == "portfolio"
        assert body["baseline"]["locale"] == "en"
        assert 0 <= body["score"] <= 100
        assert set(body["components"]) == {
            "keyword",
            "tfidf",
            "bm25",
            "skill_coverage",
            "phrases",
        }
        assert query_counter.count <= 6

    def test_match_is_deterministic(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job, _ = _seed(integration_client, auth_headers)
        first = integration_client.get(f"/api/jobs/{job['id']}/match", headers=auth_headers)
        second = integration_client.get(f"/api/jobs/{job['id']}/match", headers=auth_headers)
        assert first.json() == second.json()

    def test_match_with_application_uses_its_resume(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        job, app = _seed(integration_client, auth_headers)
        put = integration_client.put(
            f"/api/applications/{app['id']}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert put.status_code == 200
        query_counter.count = 0
        response = integration_client.get(
            f"/api/jobs/{job['id']}/match",
            params={"applicationId": app["id"]},
            headers=auth_headers,
        )
        assert response.status_code == 200
        baseline = response.json()["baseline"]
        assert baseline["kind"] == "resume"
        assert baseline["applicationId"] == app["id"]
        assert query_counter.count <= 7

    def test_match_application_endpoint(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        _, app = _seed(integration_client, auth_headers)
        response = integration_client.get(
            f"/api/applications/{app['id']}/match", headers=auth_headers
        )
        assert response.status_code == 200
        # no resume stored yet -> portfolio baseline
        assert response.json()["baseline"]["kind"] == "portfolio"

    def test_match_unknown_locale_422(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job, _ = _seed(integration_client, auth_headers)
        response = integration_client.get(
            f"/api/jobs/{job['id']}/match", params={"locale": "fr"}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_match_inline(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
    ) -> None:
        response = integration_client.post(
            "/api/match",
            json={"job": JOB_PAYLOAD, "resume": RESUME_PAYLOAD},
            headers=auth_headers,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["baseline"]["kind"] == "resume"
        assert body["baseline"]["locale"] == "en"
        assert 0 <= body["score"] <= 100

    def test_match_requires_auth(self, integration_client: TestClient) -> None:
        response = integration_client.get("/api/jobs/1/match")
        assert response.status_code == 401
