"""Contract tests for tag slug boundary on job/application writes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


class TestTagSlugBoundary:
    def test_job_create_and_patch_reject_non_slug_tags(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        for tags in ([""], ["has space"], ["under_score"]):
            response = api_client.post(
                "/api/jobs", json={**JOB_PAYLOAD, "tags": tags}, headers=auth_headers
            )
            assert response.status_code == 422

        created = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "tags": ["Remote-OK", "backend"]},
            headers=auth_headers,
        )
        assert created.status_code == 201
        job = created.json()
        assert job["tags"] == ["backend", "remote-ok"]

        patched = api_client.patch(
            f"/api/jobs/{job['id']}", json={"tags": ["bad tag"]}, headers=auth_headers
        )
        assert patched.status_code == 422

    def test_application_create_and_patch_reject_non_slug_tags(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()

        for tags in ([""], ["has space"], ["under_score"]):
            response = api_client.post(
                "/api/applications",
                json={"jobId": job["id"], "tags": tags},
                headers=auth_headers,
            )
            assert response.status_code == 422

        created = api_client.post(
            "/api/applications",
            json={"jobId": job["id"], "tags": ["FinTech"]},
            headers=auth_headers,
        )
        assert created.status_code == 201
        app = created.json()
        assert app["tags"] == ["fintech"]

        patched = api_client.patch(
            f"/api/applications/{app['id']}",
            json={"tags": ["bad tag"]},
            headers=auth_headers,
        )
        assert patched.status_code == 422
