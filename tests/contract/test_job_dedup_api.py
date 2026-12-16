"""Contract tests for the duplicate-opening scan (ADR 0036)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


class TestJobDuplicates:
    def test_requires_api_key(self, api_client: TestClient) -> None:
        response = api_client.get("/api/jobs/duplicates")
        assert response.status_code == 401

    def test_single_job_yields_no_groups(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/jobs/duplicates", headers=auth_headers)
        assert response.status_code == 200, response.text
        assert response.json() == {"groups": []}

    def test_cross_source_duplicate_is_grouped(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        seeded = api_client.get("/api/jobs/1", headers=auth_headers)
        assert seeded.status_code == 200
        original = seeded.json()
        second = api_client.post(
            "/api/jobs",
            json={
                "source": "greenhouse",
                "url": "https://boards.greenhouse.io/acme/jobs/9",
                "title": original["title"],
                "company": original["company"],
                "location": "Remote",
                "remote": True,
                "area": original["area"],
                "level": original["level"],
            },
            headers=auth_headers,
        )
        assert second.status_code == 201, second.text
        second_id = second.json()["id"]
        response = api_client.get("/api/jobs/duplicates", headers=auth_headers)
        assert response.status_code == 200
        groups = response.json()["groups"]
        assert len(groups) == 1
        assert sorted(groups[0]["jobIds"]) == sorted([1, second_id])
        assert groups[0]["canonicalKey"]

    @pytest.mark.parametrize("limit", ["0", "501", "abc"])
    def test_limit_bounds(
        self, api_client: TestClient, auth_headers: dict[str, str], limit: str
    ) -> None:
        response = api_client.get(
            "/api/jobs/duplicates", params={"limit": limit}, headers=auth_headers
        )
        assert response.status_code == 422
