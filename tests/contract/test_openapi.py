"""Contract tests for the OpenAPI document and docs endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_documents_health_and_readyz(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    assert "/api/health" in spec["paths"]
    assert "get" in spec["paths"]["/api/health"]
    assert "/api/readyz" in spec["paths"]
    assert "get" in spec["paths"]["/api/readyz"]
    for path in ("/api/jobs", "/api/jobs/stats", "/api/applications", "/api/portfolio"):
        assert path in spec["paths"]
    assert "/api/messages" not in spec["paths"]


def test_docs_enabled_outside_production(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
