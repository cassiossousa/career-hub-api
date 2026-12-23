"""Tests for infrastructure configuration."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.config import (
    MIN_API_KEY_LENGTH,
    Settings,
    get_database_url,
    normalize_database_url,
)


def test_normalize_postgres_scheme() -> None:
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )


def test_normalize_postgresql_scheme() -> None:
    assert (
        normalize_database_url("postgresql://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )


def test_normalize_preserves_query_string() -> None:
    assert (
        normalize_database_url("postgres://u:p@h/db?sslmode=require")
        == "postgresql+psycopg://u:p@h/db?sslmode=require"
    )


def test_normalize_psycopg_url_unchanged() -> None:
    url = "postgresql+psycopg://u:p@h/db"
    assert normalize_database_url(url) == url


def test_normalize_non_postgres_unchanged() -> None:
    assert normalize_database_url("sqlite:///app.db") == "sqlite:///app.db"


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": "postgres://u:p@h/db",
        "api_key": "k" * MIN_API_KEY_LENGTH,
        "environment": "test",
    }
    values.update(overrides)
    return Settings.model_validate({**values, "_env_file": None})


def test_settings_requires_api_key() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url=SecretStr("postgres://u:p@h/db"), _env_file=None)


def test_settings_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    # The integration suite's session fixture exports DATABASE_URL for the
    # rest of the pytest session; this test must not depend on ambient env.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(api_key=SecretStr("k" * MIN_API_KEY_LENGTH), _env_file=None)


def test_api_key_must_meet_min_length() -> None:
    with pytest.raises(ValidationError):
        _settings(api_key="short")


def test_sqlalchemy_url_normalizes_secret() -> None:
    settings = _settings(database_url="postgres://u:p@h/db?sslmode=require")
    assert settings.sqlalchemy_url == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_allowed_origins_parses_csv() -> None:
    settings = _settings(cors_allowed_origins="https://a.example, https://b.example,")
    assert settings.allowed_origins == ["https://a.example", "https://b.example"]


def test_allowed_origins_empty_by_default() -> None:
    assert _settings().allowed_origins == []


def test_ingestion_sources_defaults_to_solides() -> None:
    assert _settings().ingestion_source_set == frozenset({JobSource.SOLIDES})


def test_ingestion_sources_parses_csv() -> None:
    settings = _settings(ingestion_sources="solides, gupy,remote,")
    assert settings.ingestion_source_set == frozenset(
        {JobSource.SOLIDES, JobSource.GUPY, JobSource.REMOTE}
    )


def test_ingestion_sources_empty_disables_all() -> None:
    assert _settings(ingestion_sources="").ingestion_source_set == frozenset()


def test_ingestion_sources_rejects_unknown_value() -> None:
    with pytest.raises(ValidationError):
        _settings(ingestion_sources="solides,bogus")


def test_ingestion_stale_days_defaults_to_30() -> None:
    assert _settings().ingestion_stale_days == 30


def test_ingestion_stale_days_is_configurable() -> None:
    assert _settings(ingestion_stale_days=7).ingestion_stale_days == 7


def test_ashby_orgs_parses_csv() -> None:
    settings = _settings(ingestion_ashby_orgs="acme-corp, globex,")
    assert settings.ashby_orgs == ("acme-corp", "globex")


def test_ashby_orgs_empty_by_default() -> None:
    assert _settings().ashby_orgs == ()


def test_docs_disabled_in_production_by_default() -> None:
    assert _settings(environment="production").docs_enabled is False


def test_docs_enabled_outside_production_by_default() -> None:
    assert _settings(environment="development").docs_enabled is True


def test_enable_docs_overrides_environment() -> None:
    assert _settings(environment="production", enable_docs=True).docs_enabled is True
    assert _settings(environment="development", enable_docs=False).docs_enabled is False


def test_otel_service_name_defaults_to_repo_name() -> None:
    assert _settings().otel_service_name == "career-hub-api"


def test_get_database_url_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    assert get_database_url() == "postgresql+psycopg://u:p@h/db"


def test_get_database_url_requires_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError) as excinfo:
        get_database_url()
    assert str(excinfo.value) == "DATABASE_URL environment variable is required"


def test_normalize_is_idempotent() -> None:
    url = "postgres://u:p@h/db"
    once = normalize_database_url(url)
    assert normalize_database_url(once) == once
