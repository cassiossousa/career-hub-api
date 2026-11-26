"""Integration tests for profile facts against real PostgreSQL."""

from __future__ import annotations

from fastapi.testclient import TestClient
from httpx import Response


def _put(
    client: TestClient, headers: dict[str, str], key: str, body: dict[str, object]
) -> Response:
    response: Response = client.put(f"/api/facts/{key}", json=body, headers=headers)
    return response


class TestProfileFactsPersistence:
    def test_upsert_is_idempotent_and_persists(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        body: dict[str, object] = {"category": "work_authorization", "value": "Yes"}
        first = _put(integration_client, auth_headers, "work_authorization", body)
        assert first.status_code == 200, first.text
        created_at = first.json()["createdAt"]

        second = _put(
            integration_client,
            auth_headers,
            "work_authorization",
            {"category": "work_authorization", "value": "No"},
        )
        assert second.status_code == 200
        assert second.json()["createdAt"] == created_at
        assert second.json()["value"] == "No"

        listed = integration_client.get("/api/facts", headers=auth_headers)
        assert listed.json()["total"] == 1

    def test_unique_key_enforced(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _put(
            integration_client,
            auth_headers,
            "portfolio_url",
            {"category": "links", "value": "https://example.com"},
        )
        # Key normalization: "Portfolio_Url" resolves to the same row.
        replaced = _put(
            integration_client,
            auth_headers,
            "Portfolio_Url",
            {"category": "links", "value": "https://other.example.com"},
        )
        assert replaced.status_code == 200
        assert integration_client.get("/api/facts", headers=auth_headers).json()["total"] == 1

    def test_delete_then_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _put(
            integration_client,
            auth_headers,
            "notice_period",
            {"category": "logistics", "value": "30 days"},
        )
        assert (
            integration_client.delete("/api/facts/notice_period", headers=auth_headers).status_code
            == 204
        )
        assert (
            integration_client.get("/api/facts/notice_period", headers=auth_headers).status_code
            == 404
        )
