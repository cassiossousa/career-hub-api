"""Contract tests for the job-tracker API surface (auth, CRUD, errors)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.api.dependencies import (
    get_application_service,
    get_job_service,
    get_portfolio_service,
)
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.portfolio import PortfolioService
from tests.unit.test_services import (
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    _job_base,
    _portfolio,
)

JOB_PAYLOAD = {
    "source": "manual",
    "url": "https://example.com/jobs/1",
    "title": "Backend Dev",
    "company": "Acme",
    "location": "Salvador",
    "area": "backend",
    "level": "junior",
}

PORTFOLIO_PAYLOAD = {
    "basics": {
        "fullName": "Cassio",
        "headline": {"en": "Backend developer"},
        "subtitle": {"en": "Builds APIs"},
        "username": "cassi",
        "location": {"en": "Brazil"},
    }
}


@pytest.fixture
def api_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)
    jobs = FakeJobRepository([_job_base(1)])
    apps = FakeApplicationRepository()
    portfolio = FakePortfolioRepository(_portfolio())
    app.dependency_overrides[get_job_service] = lambda: JobService(jobs, portfolio)
    app.dependency_overrides[get_application_service] = lambda: ApplicationService(
        apps, jobs, portfolio
    )
    app.dependency_overrides[get_portfolio_service] = lambda: PortfolioService(portfolio)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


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


class TestPortfolio:
    def test_portfolio_roundtrip(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        fetched = api_client.get("/api/portfolio", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["basics"]["fullName"] == "Cassio"

        updated = api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "filters": {"remoteOnly": True}},
            headers=auth_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["filters"]["remoteOnly"] is True

    def test_portfolio_rejects_extra(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put(
            "/api/portfolio", json={**PORTFOLIO_PAYLOAD, "nope": 1}, headers=auth_headers
        )
        assert response.status_code == 422


class TestRemovedSurface:
    def test_messages_api_is_gone(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        assert api_client.get("/api/messages", headers=auth_headers).status_code == 404
        assert api_client.post("/api/messages", json={}, headers=auth_headers).status_code == 404


class TestFuzzRegressions:
    """Contract guarantees the OpenAPI fuzzer relies on (schemathesis findings)."""

    HUGE_ID = 9_223_372_036_854_775_808  # BIGINT_MAX + 1

    def test_huge_path_id_returns_422_not_500(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        for path in (
            f"/api/jobs/{self.HUGE_ID}",
            f"/api/applications/{self.HUGE_ID}",
        ):
            assert api_client.get(path, headers=auth_headers).status_code == 422
        assert (
            api_client.patch(
                f"/api/applications/{self.HUGE_ID}", json={}, headers=auth_headers
            ).status_code
            == 422
        )

    def test_huge_job_id_body_returns_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/applications", json={"jobId": self.HUGE_ID}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_salary_above_int4_returns_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/jobs", json={**JOB_PAYLOAD, "salaryMin": 2_147_483_648}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_future_posted_at_returns_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "postedAt": "2999-01-01T00:00:00Z"},
            headers=auth_headers,
        )
        assert response.status_code == 422

    def test_integral_float_accepted_for_int_fields(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # JSON has one number type: 7.0 is a valid integer on the wire.
        response = api_client.patch(
            "/api/jobs/1",
            json={"matchScore": 88.0, "requirements": []},
            headers=auth_headers,
        )
        assert response.status_code == 200

    def test_allow_header_lists_all_methods_on_parameterized_path(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.delete("/api/jobs/1", headers=auth_headers)
        assert response.status_code == 405
        allow = response.headers["allow"]
        assert "GET" in allow
        assert "PATCH" in allow
        stats = api_client.options("/api/jobs/stats", headers=auth_headers)
        assert "PATCH" not in stats.headers.get("allow", "")
