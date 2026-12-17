"""Factory wiring smoke tests: builders construct services without touching the DB."""

from __future__ import annotations

from pydantic import SecretStr
from sqlalchemy.orm import Session

from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.services.factory import build_resume_tailoring_service


def test_build_resume_tailoring_service_without_llm_config() -> None:
    settings = Settings(
        database_url=SecretStr("postgres://u:p@localhost/db"),
        api_key=SecretStr("k" * 32),
        _env_file=None,
    )
    service = build_resume_tailoring_service(Session(), settings)
    assert service.llm_enabled is False
