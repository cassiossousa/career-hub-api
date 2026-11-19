"""Unit tests for optional OpenTelemetry wiring."""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import create_engine

from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.telemetry import configure_telemetry


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "database_url": SecretStr("postgresql+psycopg://u:p@localhost:5432/db"),
        "api_key": SecretStr("k" * 32),
        "environment": "test",
        "_env_file": None,
    }
    base.update(overrides)
    return Settings.model_validate(base)


def test_noop_without_endpoint() -> None:
    app = FastAPI()
    engine = create_engine("sqlite://")
    try:
        configure_telemetry(app, engine, _settings())
    finally:
        engine.dispose()


def test_enabled_with_endpoint() -> None:
    app = FastAPI()
    engine = create_engine("sqlite://")
    settings = _settings(
        otel_exporter_otlp_endpoint="http://127.0.0.1:4318/v1/traces",
        otel_service_name="test-service",
    )
    try:
        configure_telemetry(app, engine, settings)
    finally:
        engine.dispose()
