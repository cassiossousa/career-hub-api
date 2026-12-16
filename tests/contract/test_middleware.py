"""Contract tests for security headers, docs gating, and body limits."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from job_tracker_api.api.application import create_app
from job_tracker_api.api.middleware import MAX_BODY_BYTES
from job_tracker_api.infrastructure.config import Settings
from tests.conftest import TEST_API_KEY, TEST_DATABASE_URL


def test_security_headers_present(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"
    assert "camera=()" in headers["permissions-policy"]


def test_hsts_absent_outside_production(client: TestClient) -> None:
    assert "strict-transport-security" not in client.get("/api/health").headers


def test_hsts_and_docs_gating_in_production() -> None:
    settings = Settings(
        database_url=SecretStr(TEST_DATABASE_URL),
        api_key=SecretStr(TEST_API_KEY),
        environment="production",
        _env_file=None,
    )
    app = create_app(settings)
    with TestClient(app) as prod_client:
        health = prod_client.get("/api/health")
        assert "strict-transport-security" in health.headers
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404


def test_oversized_body_returns_413(client: TestClient) -> None:
    response = client.post(
        "/api/health",
        content=b"x" * (MAX_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_request_id_header_present(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    request_id = response.headers.get("x-request-id")
    assert request_id is not None
    assert len(request_id) == 32


def _cors_client() -> TestClient:
    settings = Settings(
        database_url=SecretStr(TEST_DATABASE_URL),
        api_key=SecretStr(TEST_API_KEY),
        environment="test",
        cors_allowed_origins="https://app.example.com, https://admin.example.com",
        _env_file=None,
    )
    return TestClient(create_app(settings))


def test_cors_allows_configured_origin() -> None:
    with _cors_client() as client:
        response = client.get("/api/health", headers={"Origin": "https://app.example.com"})
        assert response.headers["access-control-allow-origin"] == "https://app.example.com"


def test_cors_rejects_unlisted_origin() -> None:
    with _cors_client() as client:
        response = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in response.headers


def test_cors_preflight_returns_configured_policy() -> None:
    with _cors_client() as client:
        response = client.options(
            "/api/health",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "https://app.example.com"
        methods = {m.strip() for m in response.headers["access-control-allow-methods"].split(",")}
        assert methods == {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
        assert (
            response.headers["access-control-allow-headers"]
            == "Accept, Accept-Language, Authorization, Content-Language, Content-Type"
        )
        assert response.headers["access-control-max-age"] == "600"
        assert response.headers.get("access-control-allow-credentials") in (None, "false")


def test_cors_absent_without_configured_origins(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "https://app.example.com"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_middleware_kwargs_are_explicit() -> None:
    settings = Settings(
        database_url=SecretStr(TEST_DATABASE_URL),
        api_key=SecretStr(TEST_API_KEY),
        environment="test",
        cors_allowed_origins="https://app.example.com",
        _env_file=None,
    )
    app = create_app(settings)
    cors = [m for m in app.user_middleware if "allow_origins" in m.kwargs]
    assert len(cors) == 1
    assert cors[0].kwargs["allow_origins"] == ["https://app.example.com"]
    assert cors[0].kwargs["allow_credentials"] is False
    assert cors[0].kwargs["max_age"] == 600


def test_create_app_registers_lifespan(settings: Settings) -> None:
    app = create_app(settings)
    assert app.router.lifespan_context is not None


def test_create_app_wires_telemetry_with_app_engine_settings(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        "job_tracker_api.api.application.configure_telemetry",
        lambda *args: calls.append(args),
    )
    app = create_app(settings)
    assert calls == [(app, app.state.engine, settings)]
