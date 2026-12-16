"""Contract tests for the consistent error envelope."""

from __future__ import annotations

from fastapi.testclient import TestClient

from job_tracker_api.api.middleware import MAX_BODY_BYTES


def test_unknown_route_returns_404_envelope(client: TestClient) -> None:
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_method_not_allowed_returns_405_with_allow_header(client: TestClient) -> None:
    response = client.delete("/api/health")
    assert response.status_code == 405
    body = response.json()
    assert body["error"]["code"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


def test_oversized_body_returns_413(client: TestClient) -> None:
    response = client.post(
        "/api/health",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
