"""Factory wiring smoke tests: builders construct services without touching the DB."""

from __future__ import annotations

from typing import cast

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session

from job_tracker_api.domain.ingestion import JobFetcher
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.derived_content import (
    DerivedPortfolioRepository,
    DerivedResumeRepository,
)
from job_tracker_api.infrastructure.github import GithubRestClient
from job_tracker_api.infrastructure.ingestion_fetchers import FetcherTuning
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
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


def _assert_session_wiring(service: object, session: Session) -> None:
    """Every ``_session`` reachable from ``service`` must be ``session``."""
    stack: list[tuple[object, int]] = [(service, 0)]
    seen: set[int] = set()
    while stack:
        obj, depth = stack.pop()
        if depth > 5 or id(obj) in seen:
            continue
        seen.add(id(obj))
        state = getattr(obj, "__dict__", None)
        if not isinstance(state, dict):
            continue
        if "_session" in state:
            assert state["_session"] is session
        stack.extend((value, depth + 1) for value in state.values())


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
    settings = Settings(
        database_url=SecretStr("postgres://u:p@localhost/db"),
        api_key=SecretStr("k" * 32),
        github_username="octocat",
        github_token=SecretStr("gh-tok"),
        github_projects_cache_ttl_seconds=42,
        _env_file=None,
    )
    service = build_github_projects_service(settings)
    assert isinstance(service, GithubProjectsService)
    deps = vars(service)
    source = deps["_source"]
    assert isinstance(source, GithubRestClient)
    assert deps["_username"] == "octocat"
    assert deps["_ttl"] == 42
    headers = vars(source)["_client"].headers
    assert headers["authorization"] == "Bearer gh-tok"


def test_build_ingestion_service_wires_deps() -> None:
    session = _session()
    service = build_ingestion_service(session, _settings())
    assert isinstance(service, IngestionService)
    deps = vars(service)
    assert isinstance(deps["_jobs"], SqlAlchemyJobRepository)
    assert isinstance(deps["_runs"], SqlAlchemyIngestionRunRepository)
    assert isinstance(deps["_portfolio"], DerivedPortfolioRepository)
    assert deps["_fetchers"] is not None
    assert deps["_requirement_extractor"] is None
    _assert_session_wiring(service, session)


def _ingestion_settings() -> Settings:
    return Settings(
        database_url=SecretStr("postgres://u:p@localhost/db"),
        api_key=SecretStr("k" * 32),
        ingestion_live_fetch=False,
        ingestion_greenhouse_boards="acme, globex",
        ingestion_lever_companies="initech",
        ingestion_ashby_orgs="acme-corp",
        ingestion_google_jobs_api_key=SecretStr("gkey"),
        ingestion_google_jobs_query="backend dev",
        ingestion_google_jobs_location="sao paulo",
        ingestion_google_jobs_gl="us",
        ingestion_google_jobs_match_query="python",
        ingestion_empregos_keywords="django, fastapi",
        ingestion_solides_profile_context="backend ctx",
        ingestion_solides_search_queries="q1;q2",
        ingestion_sources="solides, gupy",
        _env_file=None,
    )


def test_build_ingestion_service_wires_fetcher_tuning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every FetcherTuning field must reach ``build_fetchers`` unchanged."""
    captured: dict[str, object] = {}

    def fake_fetchers(
        http: PoliteHttpClient,
        *,
        live: bool,
        tuning: FetcherTuning,
        sources: frozenset[JobSource] | None = None,
    ) -> dict[JobSource, JobFetcher]:
        captured["http"] = http
        captured["live"] = live
        captured["tuning"] = tuning
        captured["sources"] = sources
        return {}

    monkeypatch.setattr("job_tracker_api.services.factory.build_fetchers", fake_fetchers)
    service = build_ingestion_service(_session(), _ingestion_settings())
    assert vars(service)["_fetchers"] == {}

    http = captured["http"]
    assert isinstance(http, PoliteHttpClient)
    assert captured["live"] is False
    assert captured["sources"] == frozenset({JobSource.SOLIDES, JobSource.GUPY})
    tuning = captured["tuning"]
    assert isinstance(tuning, FetcherTuning)
    assert tuning.greenhouse_boards == ("acme", "globex")
    assert tuning.lever_companies == ("initech",)
    assert tuning.ashby_orgs == ("acme-corp",)
    assert tuning.google_jobs_api_key == "gkey"
    assert tuning.google_jobs_query == "backend dev"
    assert tuning.google_jobs_location == "sao paulo"
    assert tuning.google_jobs_gl == "us"
    assert tuning.google_jobs_match_query == "python"
    assert tuning.empregos_keywords == ("django", "fastapi")
    assert tuning.solides_profile_context == "backend ctx"
    assert tuning.solides_search_queries == ("q1", "q2")


def test_build_ingestion_service_wires_requirement_extractor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The extractor must be built with settings and the shared HTTP client."""
    captured: dict[str, object] = {}
    sentinel = object()

    def fake_extractor(settings: Settings, *, http: PoliteHttpClient | None = None) -> object:
        captured["settings"] = settings
        captured["http"] = http
        return sentinel

    def fake_fetchers(
        http: PoliteHttpClient,
        *,
        live: bool,
        tuning: FetcherTuning,
        sources: frozenset[JobSource] | None = None,
    ) -> dict[JobSource, JobFetcher]:
        captured["fetcher_http"] = http
        return {}

    monkeypatch.setattr(
        "job_tracker_api.services.factory.build_requirement_extractor", fake_extractor
    )
    monkeypatch.setattr("job_tracker_api.services.factory.build_fetchers", fake_fetchers)
    settings = _ingestion_settings()
    service = build_ingestion_service(_session(), settings)

    assert vars(service)["_requirement_extractor"] is sentinel
    assert captured["settings"] is settings
    assert captured["http"] is captured["fetcher_http"]


def test_build_resume_tailoring_service_wires_llm_drafter() -> None:
    """With llm_* config + opt-in, the drafter must be wired, not None."""
    session = _session()
    settings = Settings(
        database_url=SecretStr("postgres://u:p@localhost/db"),
        api_key=SecretStr("k" * 32),
        llm_base_url="https://llm.example.com",
        llm_api_key=SecretStr("llm-key"),
        llm_model="test-model",
        llm_monthly_token_budget=1000,
        llm_resume_tailoring_enabled=True,
        _env_file=None,
    )
    service = build_resume_tailoring_service(session, settings)
    assert vars(service)["_drafter"] is not None
    _assert_session_wiring(service, session)
