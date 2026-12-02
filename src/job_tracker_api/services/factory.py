"""Service construction helpers: wire repositories into services per request."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.apply_forms import AtsGateway
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.github import GithubRestClient
from job_tracker_api.infrastructure.ingestion_fetchers import build_fetchers
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
    SqlAlchemyApplicationRepository,
    SqlAlchemyApplyRunRepository,
    SqlAlchemyContactRepository,
    SqlAlchemyCoverLetterRepository,
    SqlAlchemyFilterPresetRepository,
    SqlAlchemyIngestionRunRepository,
    SqlAlchemyInterviewRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyOfferRepository,
    SqlAlchemyPortfolioRepository,
    SqlAlchemyProfileFactRepository,
    SqlAlchemyResumeRepository,
    SqlAlchemySkillRepository,
)
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.apply_fill import ApplyFillService
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from job_tracker_api.services.apply_processor import ApplyRunProcessor
from job_tracker_api.services.apply_runs import ApplyRunService
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.factory_llm import (
    build_requirement_extractor,
    build_resume_tailoring_drafter,
)
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.ingestion import IngestionService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resume_tailoring import ResumeTailoringService
from job_tracker_api.services.resumes import ResumeService
from job_tracker_api.services.skills import SkillService


def _portfolio_repo(session: Session) -> PortfolioRepository:
    return SqlAlchemyPortfolioRepository(session)


def _application_repo(session: Session) -> ApplicationRepository:
    return SqlAlchemyApplicationRepository(session)


def _resume_repo(session: Session) -> ResumeRepository:
    return SqlAlchemyResumeRepository(session)


def build_job_service(session: Session) -> JobService:
    return JobService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _application_repo(session),
    )


def build_application_service(session: Session) -> ApplicationService:
    return ApplicationService(
        _application_repo(session),
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _resume_repo(session),
        SqlAlchemyApplicationEventRepository(session),
    )


def build_interview_service(session: Session) -> InterviewService:
    return InterviewService(
        SqlAlchemyInterviewRepository(session),
        _application_repo(session),
        SqlAlchemyJobRepository(session),
    )


def build_contact_service(session: Session) -> ContactService:
    contacts = SqlAlchemyContactRepository(session)
    return ContactService(contacts, contacts, _application_repo(session))


def build_cover_letter_service(session: Session) -> CoverLetterService:
    return CoverLetterService(SqlAlchemyCoverLetterRepository(session), _application_repo(session))


def build_offer_service(session: Session) -> OfferService:
    return OfferService(SqlAlchemyOfferRepository(session), _application_repo(session))


def build_portfolio_service(session: Session) -> PortfolioService:
    return PortfolioService(_portfolio_repo(session))


def build_resume_service(session: Session) -> ResumeService:
    return ResumeService(
        _resume_repo(session),
        _application_repo(session),
    )


def build_match_service(session: Session) -> MatchService:
    return MatchService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _resume_repo(session),
        _application_repo(session),
    )


def build_skill_service(session: Session) -> SkillService:
    return SkillService(SqlAlchemySkillRepository(session), _resume_repo(session))


def build_filter_preset_service(session: Session) -> FilterPresetService:
    return FilterPresetService(SqlAlchemyFilterPresetRepository(session))


def build_export_service(session: Session) -> ExportService:
    return ExportService(_application_repo(session), SqlAlchemyJobRepository(session))


def build_profile_fact_service(session: Session) -> ProfileFactService:
    return ProfileFactService(SqlAlchemyProfileFactRepository(session))


def build_apply_run_service(
    session: Session, *, answer_drafter: ApplyAnswerDrafter | None = None
) -> ApplyRunService:
    return ApplyRunService(
        SqlAlchemyApplyRunRepository(session),
        _application_repo(session),
        SqlAlchemyJobRepository(session),
        _resume_repo(session),
        SqlAlchemyApplicationEventRepository(session),
        facts=SqlAlchemyProfileFactRepository(session),
        answer_drafter=answer_drafter,
    )


def build_resume_tailoring_service(session: Session, settings: Settings) -> ResumeTailoringService:
    return ResumeTailoringService(
        build_match_service(session),
        _resume_repo(session),
        _application_repo(session),
        SqlAlchemyJobRepository(session),
        SqlAlchemyApplicationEventRepository(session),
        drafter=build_resume_tailoring_drafter(session, settings),
    )


def build_apply_fill_service(session: Session) -> ApplyFillService:
    return ApplyFillService(
        SqlAlchemyApplyRunRepository(session),
        SqlAlchemyJobRepository(session),
        SqlAlchemyProfileFactRepository(session),
        _resume_repo(session),
        _portfolio_repo(session),
        SqlAlchemyApplicationEventRepository(session),
    )


def build_apply_run_processor(
    session: Session,
    *,
    ats: AtsGateway,
    answer_drafter: ApplyCoverLetterDrafter | None = None,
    inspect_limiter: ApplyInspectLimiter | None = None,
) -> ApplyRunProcessor:
    return ApplyRunProcessor(
        SqlAlchemyApplyRunRepository(session),
        SqlAlchemyJobRepository(session),
        _resume_repo(session),
        SqlAlchemyCoverLetterRepository(session),
        SqlAlchemyProfileFactRepository(session),
        _portfolio_repo(session),
        SqlAlchemyApplicationEventRepository(session),
        ats,
        answer_drafter=answer_drafter,
        inspect_limiter=inspect_limiter,
    )


def build_github_projects_service(settings: Settings) -> GithubProjectsService:
    """App-scoped GitHub projects feed (ADR 0041).

    Built once per app so the TTL cache survives across requests; stored on
    ``app.state`` by ``create_app`` — never per-request.
    """
    return GithubProjectsService(
        GithubRestClient(token=settings.github_token.get_secret_value()),
        username=settings.github_username,
        ttl_seconds=settings.github_projects_cache_ttl_seconds,
    )


def build_ingestion_service(session: Session, settings: Settings) -> IngestionService:
    """Wire the ingestion pipeline from runtime settings.

    Single construction point shared by the API dependency and
    ``ingestion_worker`` — board/API-key config can never drift between
    the two trigger paths again.
    """
    http = PoliteHttpClient()
    return IngestionService(
        SqlAlchemyJobRepository(session),
        SqlAlchemyIngestionRunRepository(session),
        _portfolio_repo(session),
        build_fetchers(
            http,
            live=settings.ingestion_live_fetch,
            greenhouse_boards=settings.greenhouse_boards,
            lever_companies=settings.lever_companies,
            google_jobs_api_key=settings.ingestion_google_jobs_api_key.get_secret_value(),
            google_jobs_query=settings.ingestion_google_jobs_query,
            google_jobs_location=settings.ingestion_google_jobs_location,
            google_jobs_gl=settings.ingestion_google_jobs_gl,
            google_jobs_match_query=settings.ingestion_google_jobs_match_query,
            empregos_keywords=settings.empregos_keywords,
            solides_profile_context=settings.ingestion_solides_profile_context,
            solides_search_queries=settings.solides_search_queries,
        ),
        requirement_extractor=build_requirement_extractor(settings, http=http),
    )
