"""Contract tests for the runtime match endpoints (ADR 0015)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD, PORTFOLIO_PAYLOAD

RESUME_DOC = {
    "locale": "en",
    "summary": "Backend developer focused on Python APIs",
    "basics": PORTFOLIO_PAYLOAD["basics"],
    "experience": [
        {
            "company": "Acme",
            "role": "Backend Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs in Python", "skills": ["Python"]}],
        }
    ],
    "skillGroups": [{"category": "backend", "items": ["Python"]}],
}

MATCH_BODY = {"job": JOB_PAYLOAD, "resume": RESUME_DOC}


class TestMatchAuth:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/api/jobs/1/match"),
            ("get", "/api/applications/1/match"),
            ("post", "/api/match"),
        ],
    )
    def test_requires_api_key(self, api_client: TestClient, method: str, path: str) -> None:
        response = api_client.request(method, path, json=MATCH_BODY if method == "post" else None)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


class TestMatchJob:
    def test_match_job_against_portfolio(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/jobs/1/match", headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["algorithm"] == "hybrid"
        assert body["baseline"]["kind"] == "portfolio"
        assert body["baseline"]["locale"] == "en"
        assert 0 <= body["score"] <= 100
        assert set(body["components"]) == {"keyword", "tfidf", "skill_coverage"}
        assert isinstance(body["matchedTerms"], list)
        assert isinstance(body["missingTerms"], list)
        assert isinstance(body["requirements"], list)

    def test_algorithm_selection(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        for algorithm in ("keyword", "tfidf", "hybrid"):
            response = api_client.get(
                "/api/jobs/1/match", params={"algorithm": algorithm}, headers=auth_headers
            )
            assert response.status_code == 200
            assert response.json()["algorithm"] == algorithm

    def test_invalid_algorithm_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get(
            "/api/jobs/1/match", params={"algorithm": "vibes"}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_unknown_job_404(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.get("/api/jobs/9999/match", headers=auth_headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    def test_deterministic_across_calls(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        first = api_client.get("/api/jobs/1/match", headers=auth_headers).json()
        second = api_client.get("/api/jobs/1/match", headers=auth_headers).json()
        assert first == second


class TestMatchApplication:
    def test_match_application_404_when_missing(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/applications/1/match", headers=auth_headers)
        assert response.status_code == 404


class TestMatchInline:
    def test_inline_match(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.post("/api/match", json=MATCH_BODY, headers=auth_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["baseline"]["kind"] == "resume"
        assert body["baseline"]["locale"] == "en"
        assert 0 <= body["score"] <= 100

    def test_inline_match_algorithm(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/match", json={**MATCH_BODY, "algorithm": "tfidf"}, headers=auth_headers
        )
        assert response.status_code == 200
        assert response.json()["algorithm"] == "tfidf"

    def test_inline_match_rejects_extra_fields(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/match", json={**MATCH_BODY, "bogus": 1}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_inline_match_requires_resume(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post("/api/match", json={"job": JOB_PAYLOAD}, headers=auth_headers)
        assert response.status_code == 422
