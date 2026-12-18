"""Factory wiring smoke tests: builders construct services without touching the DB."""

from __future__ import annotations

from typing import cast

from pydantic import SecretStr
from sqlalchemy.orm import Session

from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.derived_content import (
    DerivedPortfolioRepository,
    DerivedResumeRepository,
)
from job_tracker_api.infrastructure.github import GithubRestClient
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
    SqlAlchemyApplicationRepository,
    SqlAlchemyIngestionRunRepository,
    SqlAlchemyJobRepository,
)
from job_tracker_api.services.factory import (
    build_github_projects_service,
    build_ingestion_service,
    build_resume_tailoring_service,
)
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.ingestion import IngestionService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.resume_tailoring import ResumeTailoringService


def _settings() -> Settings:
    return Settings(
        database_url=SecretStr("postgres://u:p@localhost/db"),
        api_key=SecretStr("k" * 32),
        _env_file=None,
    )


def _session() -> Session:
    # Repositories only store the session; no query runs during construction.
    return cast(Session, object())


def test_build_resume_tailoring_service_without_llm_config() -> None:
    service = build_resume_tailoring_service(_session(), _settings())
    assert service.llm_enabled is False


def test_build_resume_tailoring_service_wires_deps() -> None:
    service = build_resume_tailoring_service(_session(), _settings())
    assert isinstance(service, ResumeTailoringService)
    deps = vars(service)
    assert isinstance(deps["_match"], MatchService)
    assert isinstance(deps["_resumes"], DerivedResumeRepository)
    assert isinstance(deps["_applications"], SqlAlchemyApplicationRepository)
    assert isinstance(deps["_jobs"], SqlAlchemyJobRepository)
    assert isinstance(deps["_events"], SqlAlchemyApplicationEventRepository)
    match_deps = vars(deps["_match"])
    assert isinstance(match_deps["_jobs"], SqlAlchemyJobRepository)
    assert isinstance(match_deps["_portfolio"], DerivedPortfolioRepository)
    assert isinstance(match_deps["_resumes"], DerivedResumeRepository)
    assert isinstance(match_deps["_applications"], SqlAlchemyApplicationRepository)


def test_build_github_projects_service_uses_settings() -> None:
    settings = _settings()
    service = build_github_projects_service(settings)
    assert isinstance(service, GithubProjectsService)
    deps = vars(service)
    assert isinstance(deps["_source"], GithubRestClient)
    assert deps["_username"] == settings.github_username
    assert deps["_ttl"] == settings.github_projects_cache_ttl_seconds


def test_build_ingestion_service_wires_deps() -> None:
    service = build_ingestion_service(_session(), _settings())
    assert isinstance(service, IngestionService)
    deps = vars(service)
    assert isinstance(deps["_jobs"], SqlAlchemyJobRepository)
    assert isinstance(deps["_runs"], SqlAlchemyIngestionRunRepository)
    assert isinstance(deps["_portfolio"], DerivedPortfolioRepository)
    assert deps["_fetchers"] is not None
    assert deps["_requirement_extractor"] is None
