"""Integration tests: jobs/applications/portfolio against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter

pytestmark = pytest.mark.integration

JOB_PAYLOAD: dict[str, object] = {
    "source": "gupy",
    "externalId": "gupy-123",
    "url": "https://gupy.io/job/123",
    "title": "Backend Developer",
    "company": "Acme",
    "location": "Salvador",
    "area": "backend",
    "level": "mid",
    "remote": False,
    "postedAt": "2025-06-01T12:00:00Z",
    "matchScore": 82,
    "requirements": [
        {"text": "Python 3.12", "classification": "proven", "weight": 8},
        {"text": "Kubernetes", "classification": "unproven", "weight": 4},
    ],
}

PORTFOLIO_PAYLOAD: dict[str, object] = {
    "basics": {
        "fullName": "Cassio",
        "headline": {"en": "Backend developer", "pt-BR": "Dev backend"},
        "subtitle": {"en": "Builds APIs"},
        "username": "cassi",
        "location": {"en": "Brazil"},
    },
    "experience": [
        {
            "company": "Acme",
            "role": {"en": "Software Engineer"},
            "start": "2023-01",
            "bullets": [{"text": {"en": "Built APIs"}, "skills": ["Python", "FastAPI"]}],
        }
    ],
    "skillGroups": [{"category": "backend", "items": ["Python", "TypeScript"]}],
    "filters": {"levels": ["mid", "senior"], "remoteOnly": True},
}


def _create_job(
    client: TestClient, headers: dict[str, str], **overrides: object
) -> dict[str, object]:
    payload = {**JOB_PAYLOAD, **overrides}
    response = client.post("/api/jobs", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    result: dict[str, object] = response.json()
    return result


class TestJobs:
    def test_crud_roundtrip(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = _create_job(integration_client, auth_headers)
        job_id = job["id"]
        assert isinstance(job_id, int)
        assert job_id > 0
        requirements = job["requirements"]
        assert isinstance(requirements, list)
        assert requirements[0]["classification"] == "proven"
        assert job["matchScore"] == 82
        created_at = job["createdAt"]
        assert isinstance(created_at, str)
        assert created_at.endswith("Z")

        fetched = integration_client.get(f"/api/jobs/{job['id']}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["title"] == "Backend Developer"

        patched = integration_client.patch(
            f"/api/jobs/{job['id']}",
            json={"level": "senior", "matchScore": 91},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["level"] == "senior"
        assert patched.json()["matchScore"] == 91

    def test_dedup_by_url_and_source_external_id(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _create_job(integration_client, auth_headers)
        same_url = integration_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "externalId": "other", "url": JOB_PAYLOAD["url"]},
            headers=auth_headers,
        )
        assert same_url.status_code == 409
        same_ext = integration_client.post(
            "/api/jobs",
            json={
                **JOB_PAYLOAD,
                "url": "https://different.example.com/x",
                "externalId": "gupy-123",
            },
            headers=auth_headers,
        )
        assert same_ext.status_code == 409
        # same external id under a different source is a distinct job
        other_source = _create_job(
            integration_client,
            auth_headers,
            source="solides",
            url="https://different.example.com/x",
            externalId="gupy-123",
        )
        assert other_source["source"] == "solides"

    def test_list_filters_sort_and_pagination(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        _create_job(integration_client, auth_headers)
        _create_job(
            integration_client,
            auth_headers,
            externalId="gupy-456",
            url="https://gupy.io/job/456",
            title="Frontend Dev",
            area="frontend",
            level="senior",
            remote=True,
            matchScore=95,
        )
        query_counter.count = 0
        response = integration_client.get(
            "/api/jobs",
            params={
                "area": "backend",
                "level": "mid",
                "minMatchScore": 50,
                "maxAgeDays": 3650,
                "sort": "match_score_desc",
                "limit": 10,
            },
            headers=auth_headers,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["jobs"][0]["title"] == "Backend Developer"
        assert query_counter.count <= 3

        remote_only = integration_client.get(
            "/api/jobs", params={"remoteOnly": "true"}, headers=auth_headers
        )
        assert remote_only.json()["total"] == 1
        assert remote_only.json()["jobs"][0]["title"] == "Frontend Dev"

    def test_max_age_days_excludes_old_jobs(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _create_job(
            integration_client,
            auth_headers,
            postedAt="2020-01-01T00:00:00Z",
        )
        from datetime import UTC, datetime, timedelta

        fresh = _create_job(
            integration_client,
            auth_headers,
            externalId="gupy-789",
            url="https://gupy.io/job/789",
            postedAt=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        )
        response = integration_client.get(
            "/api/jobs", params={"maxAgeDays": 7}, headers=auth_headers
        )
        jobs = response.json()["jobs"]
        assert [j["id"] for j in jobs] == [fresh["id"]]

    def test_stats_endpoint(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _create_job(integration_client, auth_headers)
        response = integration_client.get("/api/jobs/stats", headers=auth_headers)
        assert response.status_code == 200
        stats = response.json()
        assert stats["total"] >= 1
        assert stats["bySource"]["gupy"] >= 1
        assert stats["byArea"]["backend"] >= 1
        assert stats["avgMatchScore"] is not None

    def test_missing_job_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = integration_client.get("/api/jobs/999999", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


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
        job = _create_job(integration_client, auth_headers)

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


class TestPortfolio:
    def test_singleton_upsert_and_get(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        query_counter.count = 0
        put = integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        assert put.status_code == 200, put.text
        doc = put.json()
        assert doc["basics"]["fullName"] == "Cassio"
        assert doc["basics"]["headline"]["pt-BR"] == "Dev backend"
        assert doc["filters"]["levels"] == ["mid", "senior"]
        assert doc["filters"]["remoteOnly"] is True
        assert doc["skillGroups"][0]["category"] == "backend"
        assert query_counter.count <= 3

        # second PUT replaces the singleton (same id, no new row)
        basics = PORTFOLIO_PAYLOAD["basics"]
        assert isinstance(basics, dict)
        updated: dict[str, object] = {
            **PORTFOLIO_PAYLOAD,
            "basics": {**basics, "fullName": "Cassio R."},
        }
        put2 = integration_client.put("/api/portfolio", json=updated, headers=auth_headers)
        assert put2.status_code == 200
        assert put2.json()["id"] == doc["id"]
        assert put2.json()["basics"]["fullName"] == "Cassio R."

        got = integration_client.get("/api/portfolio", headers=auth_headers)
        assert got.status_code == 200
        assert got.json()["experience"][0]["bullets"][0]["skills"] == [
            "Python",
            "FastAPI",
        ]
