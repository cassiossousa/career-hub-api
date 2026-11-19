"""Contract tests for auth, jobs, and applications endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


class TestAuth:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/api/jobs"),
            ("post", "/api/jobs"),
            ("get", "/api/jobs/stats"),
            ("get", "/api/applications"),
            ("post", "/api/applications"),
            ("get", "/api/portfolio"),
            ("put", "/api/portfolio"),
            ("get", "/api/resumes"),
            ("post", "/api/resumes"),
            ("get", "/api/resumes/1"),
            ("put", "/api/resumes/1"),
            ("get", "/api/applications/1/resume"),
            ("put", "/api/applications/1/resume"),
        ],
    )
    def test_requires_api_key(self, api_client: TestClient, method: str, path: str) -> None:
        response = api_client.request(method, path, json={})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json()["error"]["code"] == "unauthorized"

    def test_wrong_key_rejected(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        headers = {"Authorization": "Bearer wrong-key-wrong-key-wrong-key-1234"}
        assert api_client.get("/api/jobs", headers=headers).status_code == 401
        assert api_client.get("/api/jobs", headers=auth_headers).status_code == 200


class TestJobs:
    def test_list_jobs(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.get("/api/jobs", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["jobs"][0]["title"] == "Job 1"

    def test_list_jobs_filter_params(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get(
            "/api/jobs",
            params={"level": "senior", "remoteOnly": "true", "minMatchScore": 50},
            headers=auth_headers,
        )
        assert response.status_code == 200

    def test_pagination_bounds(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        assert api_client.get("/api/jobs?limit=0", headers=auth_headers).status_code == 422
        assert api_client.get("/api/jobs?limit=201", headers=auth_headers).status_code == 422
        assert api_client.get("/api/jobs?offset=1000001", headers=auth_headers).status_code == 422
        assert api_client.get("/api/jobs?limit=200", headers=auth_headers).status_code == 200

    def test_create_get_patch_job(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers)
        assert created.status_code == 201
        job = created.json()
        assert job["title"] == "Backend Dev"
        assert job["createdAt"].endswith("Z")

        fetched = api_client.get(f"/api/jobs/{job['id']}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["url"] == JOB_PAYLOAD["url"]

        patched = api_client.patch(
            f"/api/jobs/{job['id']}", json={"title": "Senior Backend"}, headers=auth_headers
        )
        assert patched.status_code == 200
        assert patched.json()["title"] == "Senior Backend"

    def test_create_duplicate_returns_409(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        payload = {**JOB_PAYLOAD, "url": "https://example.com/jobs/1"}
        first = api_client.post("/api/jobs", json=payload, headers=auth_headers)
        assert first.status_code == 201
        second = api_client.post("/api/jobs", json=payload, headers=auth_headers)
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "conflict"

    def test_get_missing_job_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/jobs/9999", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    def test_stats_endpoint(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.get("/api/jobs/stats", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_extra_field_rejected(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/jobs", json={**JOB_PAYLOAD, "bogus": 1}, headers=auth_headers
        )
        assert response.status_code == 422


class TestApplications:
    def test_full_pipeline(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
        created = api_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert created.status_code == 201
        app = created.json()
        assert app["status"] == "saved"

        duplicate = api_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        )
        assert duplicate.status_code == 409

        moved = api_client.patch(
            f"/api/applications/{app['id']}",
            json={"status": "interview"},
            headers=auth_headers,
        )
        assert moved.status_code == 200
        assert moved.json()["status"] == "interview"

        listed = api_client.get(
            "/api/applications", params={"status": "interview"}, headers=auth_headers
        )
        assert listed.json()["total"] == 1

    def test_application_for_missing_job_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post("/api/applications", json={"jobId": 9999}, headers=auth_headers)
        assert response.status_code == 404
