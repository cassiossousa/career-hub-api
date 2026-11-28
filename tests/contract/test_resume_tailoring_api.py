"""Contract tests for resume tailoring endpoints (ADR 0035)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.contract.test_resumes_api import RESUME_PAYLOAD


def _create_application(client: TestClient, headers: dict[str, str]) -> int:
    created = client.post("/api/applications", json={"jobId": 1}, headers=headers)
    assert created.status_code == 201, created.text
    return int(created.json()["id"])


class TestTailoringAuth:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/api/applications/1/tailoring"),
            ("post", "/api/applications/1/resume/tailor"),
        ],
    )
    def test_requires_api_key(self, api_client: TestClient, method: str, path: str) -> None:
        response = api_client.request(method, path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


class TestTailoringSuggestions:
    def test_returns_deterministic_suggestions(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app_id = _create_application(api_client, auth_headers)
        response = api_client.get(f"/api/applications/{app_id}/tailoring", headers=auth_headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert isinstance(body["missingTerms"], list)
        assert isinstance(body["unmetRequirements"], list)
        assert isinstance(body["suggestedSkillTerms"], list)
        assert isinstance(body["guidance"], list)
        assert "review_before_submit" in body["guidance"]

    def test_unknown_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/applications/9999/tailoring", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"


class TestTailorDryRun:
    def test_missing_resume_404(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        app_id = _create_application(api_client, auth_headers)
        response = api_client.post(
            f"/api/applications/{app_id}/resume/tailor", headers=auth_headers
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    def test_llm_disabled_is_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app_id = _create_application(api_client, auth_headers)
        put = api_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        assert put.status_code == 200, put.text
        assert put.json()["schemaVersion"] == 1
        response = api_client.post(
            f"/api/applications/{app_id}/resume/tailor", headers=auth_headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    def test_submitted_application_is_locked(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        app_id = _create_application(api_client, auth_headers)
        api_client.put(
            f"/api/applications/{app_id}/resume", json=RESUME_PAYLOAD, headers=auth_headers
        )
        moved = api_client.patch(
            f"/api/applications/{app_id}",
            json={"status": "applied"},
            headers=auth_headers,
        )
        assert moved.status_code == 200
        response = api_client.post(
            f"/api/applications/{app_id}/resume/tailor", headers=auth_headers
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "resume_locked"
