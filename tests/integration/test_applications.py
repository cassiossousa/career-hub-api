"""Integration tests: applications pipeline against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job

pytestmark = pytest.mark.integration


class TestApplications:
    def test_pipeline_and_constraints(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        # applications require the singleton portfolio to exist
        missing = integration_client.post(
            "/api/applications", json={"jobId": 1}, headers=auth_headers
        )
        assert missing.status_code == 404

        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers)

        query_counter.count = 0
        created = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        app = created.json()
        assert app["status"] == "saved"
        assert query_counter.count <= 4

        duplicate = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert duplicate.status_code == 409

        moved = integration_client.patch(
            f"/api/applications/{app['id']}",
            json={"status": "applied", "appliedAt": "2025-06-02"},
            headers=auth_headers,
        )
        assert moved.status_code == 200
        assert moved.json()["status"] == "applied"
        assert moved.json()["appliedAt"] == "2025-06-02"

        listed = integration_client.get(
            "/api/applications",
            params={"status": "applied", "jobId": job["id"]},
            headers=auth_headers,
        )
        assert listed.json()["total"] == 1

        missing_app = integration_client.get("/api/applications/999999", headers=auth_headers)
        assert missing_app.status_code == 404
