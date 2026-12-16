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
        assert set(body["components"]) == {
            "keyword",
            "tfidf",
            "bm25",
            "skill_coverage",
            "phrases",
        }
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

    def test_inline_match_maps_job_fields(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = {
            **JOB_PAYLOAD,
            "requirements": [{"text": "Python", "classification": "partial", "weight": 3}],
            "posted_at": "2026-01-01T00:00:00Z",
            "tags": ["backend"],
        }
        response = api_client.post(
            "/api/match", json={"job": job, "resume": RESUME_DOC}, headers=auth_headers
        )
        assert response.status_code == 200
        assert 0 <= response.json()["score"] <= 100


class TestMatchRank:
    def test_requires_api_key(self, api_client: TestClient) -> None:
        response = api_client.post("/api/match/rank", json={"jobIds": [1]})
        assert response.status_code == 401

    def test_rank_single_job(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = api_client.post("/api/match/rank", json={"jobIds": [1]}, headers=auth_headers)
        assert response.status_code == 200, response.text
        results = response.json()["results"]
        assert len(results) == 1
        assert results[0]["jobId"] == 1
        assert results[0]["result"]["baseline"]["kind"] == "portfolio"
        assert 0 <= results[0]["result"]["score"] <= 100

    def test_rank_skips_unknown_ids_and_dedupes(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/match/rank",
            json={"jobIds": [1, 9999, 1]},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert [item["jobId"] for item in response.json()["results"]] == [1]

    def test_rank_rejects_empty_and_oversized(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        for job_ids in ([], list(range(1, 202))):
            response = api_client.post(
                "/api/match/rank", json={"jobIds": job_ids}, headers=auth_headers
            )
            assert response.status_code == 422

    @pytest.mark.parametrize("job_id", [0, -1, 2**63, 2**53])
    def test_rank_rejects_out_of_range_job_ids(
        self, api_client: TestClient, auth_headers: dict[str, str], job_id: int
    ) -> None:
        response = api_client.post(
            "/api/match/rank", json={"jobIds": [job_id]}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_rank_with_application_resume_baseline(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post("/api/applications", json={"jobId": 1}, headers=auth_headers)
        assert created.status_code == 201
        app_id = created.json()["id"]
        put = api_client.put(
            f"/api/applications/{app_id}/resume",
            json=RESUME_DOC,
            headers=auth_headers,
        )
        assert put.status_code == 200, put.text
        response = api_client.post(
            "/api/match/rank",
            json={"jobIds": [1], "applicationId": app_id},
            headers=auth_headers,
        )
        assert response.status_code == 200
        result = response.json()["results"][0]["result"]
        assert result["baseline"]["kind"] == "resume"
        assert result["baseline"]["applicationId"] == app_id

    def test_rank_unknown_application_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.post(
            "/api/match/rank",
            json={"jobIds": [1], "applicationId": 9999},
            headers=auth_headers,
        )
        assert response.status_code == 404
