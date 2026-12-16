"""Contract regression tests: removed surface and fuzzer-found edge cases."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD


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
            json={"salaryMin": 5000.0, "requirements": []},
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

    def test_non_integer_path_id_does_not_match_parameterized_route(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # "{job_id:int}" keeps literal siblings like /api/jobs/stats distinct:
        # non-numeric segments 404, undeclared methods on literals get 405.
        assert api_client.get("/api/jobs/abc", headers=auth_headers).status_code == 404
        assert api_client.patch("/api/jobs/stats", headers=auth_headers).status_code == 405
        assert api_client.get("/api/applications/abc", headers=auth_headers).status_code == 404

    def test_max_age_days_overflow_returns_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # Unbounded maxAgeDays overflowed datetime.timedelta -> 500 (ST101).
        response = api_client.get(
            "/api/jobs", params={"maxAgeDays": 9_223_372_036_854_775_808}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_nul_bytes_stripped_from_text_fields(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # \x00 cannot be stored in Postgres text/jsonb; cleaning drops it.
        response = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "title": "Back\x00end Dev", "company": "A\x00cme"},
            headers=auth_headers,
        )
        assert response.status_code == 201
        assert response.json()["title"] == "Backend Dev"
        assert response.json()["company"] == "Acme"

    def test_salary_inversion_returns_422(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # Cross-field invariant JSON Schema cannot express; domain rejects.
        response = api_client.post(
            "/api/jobs",
            json={**JOB_PAYLOAD, "salaryMin": 10, "salaryMax": 5},
            headers=auth_headers,
        )
        assert response.status_code == 422
