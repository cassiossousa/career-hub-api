"""FastAPI dependencies for settings, DB sessions, and auth."""

from __future__ import annotations

import secrets
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from job_tracker_api.domain.ingestion import IngestionRun
from job_tracker_api.infrastructure import database as db_infra
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.apply_fill import ApplyFillService
from job_tracker_api.services.apply_runs import ApplyRunService
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.factory import (
    build_application_service,
    build_contact_service,
    build_cover_letter_service,
    build_export_service,
    build_filter_preset_service,
    build_ingestion_service,
    build_interaction_service,
    build_interview_service,
    build_job_service,
    build_match_service,
    build_offer_service,
    build_portfolio_service,
    build_profile_fact_service,
    build_resume_service,
    build_resume_tailoring_service,
    build_salary_benchmark_service,
    build_skill_service,
)
from job_tracker_api.services.factory_apply import (
    build_apply_fill_service,
    build_apply_run_service,
)
from job_tracker_api.services.factory_llm import build_llm_answer_drafter
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.ingestion import IngestionService
from job_tracker_api.services.interactions import InteractionService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resume_tailoring import ResumeTailoringService
from job_tracker_api.services.resumes import ResumeService
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from job_tracker_api.services.skills import SkillService

# Bearer auth + compare_digest rationale: .agents/context/0007-api-design-contract.md
bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        raise RuntimeError("Application settings are not configured")
    return settings


def get_db_session(request: Request) -> Iterator[db_infra.DbSession]:
    factory: db_infra.SessionFactory = request.app.state.session_factory
    with factory() as session:
        # SessionCommitRoute commits this before the response is sent;
        # teardown only handles the failure path.
        request.state.db_session = session
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        else:
            # Single transaction boundary per request: repositories flush,
            # SessionCommitRoute commits once the endpoint succeeds.
            session.commit()


def require_api_key(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    settings = get_app_settings(request)
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid API key",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    if not secrets.compare_digest(
        credentials.credentials,
        settings.api_key.get_secret_value(),
    ):
        raise unauthorized


def get_job_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> JobService:
    return build_job_service(session)


def get_application_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ApplicationService:
    return build_application_service(session)


def get_interaction_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> InteractionService:
    return build_interaction_service(session)


def get_interview_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> InterviewService:
    return build_interview_service(session)


def get_contact_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ContactService:
    return build_contact_service(session)


def get_cover_letter_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> CoverLetterService:
    return build_cover_letter_service(session)


def get_offer_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> OfferService:
    return build_offer_service(session)


def get_portfolio_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> PortfolioService:
    return build_portfolio_service(session)


def get_resume_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ResumeService:
    return build_resume_service(session)


def get_match_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> MatchService:
    return build_match_service(session)


def get_salary_benchmark_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> SalaryBenchmarkService:
    return build_salary_benchmark_service(session)


def get_skill_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> SkillService:
    return build_skill_service(session)


def get_filter_preset_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> FilterPresetService:
    return build_filter_preset_service(session)


def get_profile_fact_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ProfileFactService:
    return build_profile_fact_service(session)


def get_apply_run_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ApplyRunService:
    return build_apply_run_service(
        session, answer_drafter=build_llm_answer_drafter(session, settings)
    )


def get_apply_fill_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ApplyFillService:
    return build_apply_fill_service(session)


def get_export_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> ExportService:
    return build_export_service(session)


def get_resume_tailoring_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ResumeTailoringService:
    return build_resume_tailoring_service(session, settings)


def get_github_projects_service(request: Request) -> GithubProjectsService:
    """App-scoped GitHub projects feed — the TTL cache must outlive requests."""
    service = getattr(request.app.state, "github_projects_service", None)
    if not isinstance(service, GithubProjectsService):
        raise RuntimeError("GitHub projects service is not configured")
    return service


def get_ingestion_service(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> IngestionService:
    return build_ingestion_service(session, settings)


def get_commit_checkpoint(
    session: Annotated[db_infra.DbSession, Depends(get_db_session)],
) -> Callable[[IngestionRun], None]:
    """Per-source commit hook for batch ingestion.

    ``run_all`` fires slow network fetches between sources; committing after
    each one keeps the transaction from sitting idle past
    ``idle_in_transaction_session_timeout``. The commit itself stays inside
    this module — the only sanctioned transaction boundary (semgrep
    ``no-commit-outside-api-dependencies``).
    """

    def checkpoint(_run: IngestionRun) -> None:
        session.commit()

    return checkpoint
