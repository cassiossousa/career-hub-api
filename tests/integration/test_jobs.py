"""Integration tests: jobs endpoints against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import JOB_PAYLOAD, create_job

pytestmark = pytest.mark.integration


class TestJobs:
    def test_crud_roundtrip(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(integration_client, auth_headers)
        job_id = job["id"]
        assert isinstance(job_id, int)
        assert job_id > 0
        requirements = job["requirements"]
        assert isinstance(requirements, list)
        assert requirements[0]["classification"] == "proven"
        assert "matchScore" not in job
        created_at = job["createdAt"]
        assert isinstance(created_at, str)
        assert created_at.endswith("Z")

        fetched = integration_client.get(f"/api/jobs/{job['id']}", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["title"] == "Backend Developer"

        patched = integration_client.patch(
            f"/api/jobs/{job['id']}",
            json={"level": "senior"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["level"] == "senior"

    def test_dedup_by_url_and_source_external_id(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        create_job(integration_client, auth_headers)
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
        other_source = create_job(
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
        create_job(integration_client, auth_headers)
        create_job(
            integration_client,
            auth_headers,
            externalId="gupy-456",
            url="https://gupy.io/job/456",
            title="Frontend Dev",
            area="frontend",
            level="senior",
            remote=True,
        )
        query_counter.count = 0
        response = integration_client.get(
            "/api/jobs",
            params={
                "area": "backend",
                "level": "mid",
                "maxAgeDays": 3650,
                "sort": "posted_desc",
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
        create_job(
            integration_client,
            auth_headers,
            postedAt="2020-01-01T00:00:00Z",
        )
        from datetime import UTC, datetime, timedelta

        fresh = create_job(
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

    def test_job_tags_roundtrip_and_filter(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = create_job(
            integration_client,
            auth_headers,
            tags=["Remote", "Backend-Team", "remote"],
        )
        assert job["tags"] == ["backend-team", "remote"]

        patched = integration_client.patch(
            f"/api/jobs/{job['id']}",
            json={"tags": ["priority"]},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["tags"] == ["priority"]

        filtered = integration_client.get(
            "/api/jobs", params={"tag": "priority"}, headers=auth_headers
        )
        assert filtered.json()["total"] == 1
        assert filtered.json()["jobs"][0]["id"] == job["id"]

        cleared = integration_client.patch(
            f"/api/jobs/{job['id']}", json={"tags": []}, headers=auth_headers
        )
        assert cleared.status_code == 200
        assert cleared.json()["tags"] == []

    def test_stats_endpoint(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        create_job(integration_client, auth_headers)
        response = integration_client.get("/api/jobs/stats", headers=auth_headers)
        assert response.status_code == 200
        stats = response.json()
        assert stats["total"] >= 1
        assert stats["bySource"]["gupy"] >= 1
        assert stats["byArea"]["backend"] >= 1
        assert "avgMatchScore" not in stats

    def test_missing_job_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = integration_client.get("/api/jobs/999999", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
