"""Integration tests: resume endpoints against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import (
    PORTFOLIO_PAYLOAD,
    RESUME_PAYLOAD,
    create_job,
)

pytestmark = pytest.mark.integration


class TestResumes:
    def _application(self, client: TestClient, headers: dict[str, str]) -> dict[str, object]:
        put = client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=headers)
        assert put.status_code == 200
        job = create_job(client, headers)
        created = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
        assert created.status_code == 201, created.text
        result: dict[str, object] = created.json()
        return result

    def test_resume_roundtrip_and_lock(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        app = self._application(integration_client, auth_headers)
        app_id = app["id"]

        query_counter.count = 0
        put = integration_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert put.status_code == 200, put.text
        resume = put.json()
        resume_id = resume["id"]
        assert resume["submittedAt"] is None
        assert query_counter.count <= 5

        got = integration_client.get(f"/api/applications/{app_id}/resume", headers=auth_headers)
        assert got.status_code == 200
        assert got.json()["summary"] == "Backend developer focused on APIs"
        assert got.json()["locale"] == "en"

        # edit while saved
        edited = integration_client.put(
            f"/api/applications/{app_id}/resume",
            json={**RESUME_PAYLOAD, "summary": "v2 tailored"},
            headers=auth_headers,
        )
        assert edited.status_code == 200

        # submit -> freeze
        moved = integration_client.patch(
            f"/api/applications/{app_id}",
            json={"status": "applied", "appliedAt": "2025-06-02"},
            headers=auth_headers,
        )
        assert moved.status_code == 200

        locked = integration_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert locked.status_code == 409
        assert locked.json()["error"]["code"] == "resume_locked"

        # submitted document is intact and stamped
        final = integration_client.get(f"/api/resumes/{resume_id}", headers=auth_headers)
        assert final.status_code == 200
        assert final.json()["submittedAt"] is not None
        assert final.json()["summary"] == "v2 tailored"
        assert final.json()["createdAt"].endswith("Z")

        listed = integration_client.get("/api/resumes", headers=auth_headers)
        assert listed.json()["total"] == 1

    def test_resume_for_missing_application_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = integration_client.put(
            "/api/applications/999999/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert response.status_code == 404
