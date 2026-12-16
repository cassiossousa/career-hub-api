"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure.config import Settings

TEST_DATABASE_URL = "postgresql+psycopg://user:pass@localhost:5432/job_tracker"
TEST_API_KEY = "test-api-key-0123456789abcdef0123456789"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=SecretStr(TEST_DATABASE_URL),
        api_key=SecretStr(TEST_API_KEY),
        environment="test",
        _env_file=None,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_API_KEY}"}
