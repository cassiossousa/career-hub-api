"""Contract tests for profile facts."""

from __future__ import annotations

from fastapi.testclient import TestClient
from httpx import Response


def _put(
    api_client: TestClient, headers: dict[str, str], key: str, body: dict[str, object]
) -> Response:
    response: Response = api_client.put(f"/api/facts/{key}", json=body, headers=headers)
    return response


class TestProfileFacts:
    def test_upsert_get_list_delete(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = _put(
            api_client,
            auth_headers,
            "work_authorization",
            {"category": "work_authorization", "value": "Yes, authorized"},
        )
        assert created.status_code == 200, created.text
        fact = created.json()
        assert fact["key"] == "work_authorization"
        assert fact["category"] == "work_authorization"
        assert fact["sensitivity"] == "normal"
        assert fact["createdAt"]
        assert fact["updatedAt"]

        fetched = api_client.get("/api/facts/work_authorization", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["value"] == "Yes, authorized"

        listed = api_client.get("/api/facts", headers=auth_headers)
        assert listed.json()["total"] == 1

        filtered = api_client.get(
            "/api/facts", params={"category": "contact"}, headers=auth_headers
        )
        assert filtered.json()["total"] == 0

        deleted = api_client.delete("/api/facts/work_authorization", headers=auth_headers)
        assert deleted.status_code == 204
        assert (
            api_client.get("/api/facts/work_authorization", headers=auth_headers).status_code == 404
        )

    def test_upsert_replaces(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        _put(
            api_client,
            auth_headers,
            "salary_expectation",
            {"category": "compensation", "value": "150k"},
        )
        replaced = _put(
            api_client,
            auth_headers,
            "salary_expectation",
            {"category": "compensation", "value": "160k", "sensitivity": "pii"},
        )
        assert replaced.status_code == 200
        assert replaced.json()["value"] == "160k"
        assert replaced.json()["sensitivity"] == "pii"
        assert api_client.get("/api/facts", headers=auth_headers).json()["total"] == 1

    def test_key_normalization(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        response = _put(
            api_client,
            auth_headers,
            "Phone",
            {"category": "contact", "value": "+55 71 99999-0000"},
        )
        assert response.status_code == 200
        assert response.json()["key"] == "phone"

    def test_validation_errors(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        bad_category = _put(api_client, auth_headers, "k", {"category": "bogus", "value": "v"})
        assert bad_category.status_code == 422

        bad_key = _put(api_client, auth_headers, "Bad-Key!", {"category": "contact", "value": "v"})
        assert bad_key.status_code == 422

        blank_value = _put(api_client, auth_headers, "k", {"category": "contact", "value": "  "})
        assert blank_value.status_code == 422

        unknown_field = _put(
            api_client,
            auth_headers,
            "k",
            {"category": "contact", "value": "v", "extra": 1},
        )
        assert unknown_field.status_code == 422

    def test_key_pattern_rejects_non_slug_keys(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # The path pattern mirrors the domain slug rule but runs before
        # normalization: digit-leading, hyphenated, whitespace-padded, and
        # over-length keys are all 422 at the edge.
        for key in ("9lives", "bad-key", " padded", "a" * 65):
            response = _put(api_client, auth_headers, key, {"category": "contact", "value": "v"})
            assert response.status_code == 422, key

    def test_not_found(self, api_client: TestClient, auth_headers: dict[str, str]) -> None:
        assert api_client.get("/api/facts/nope", headers=auth_headers).status_code == 404
        assert api_client.delete("/api/facts/nope", headers=auth_headers).status_code == 404

    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/facts").status_code == 401
