"""Service construction helpers: wire repositories into services per request."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.derived_content import (
    DerivedPortfolioRepository,
    DerivedResumeRepository,
)
from job_tracker_api.infrastructure.fx_rates import OpenErApiFxRateProvider
from job_tracker_api.infrastructure.github import GithubRestClient
from job_tracker_api.infrastructure.ingestion_fetchers import (
    FetcherTuning,
    build_fetchers,
)
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
    SqlAlchemyApplicationRepository,
    SqlAlchemyContactRepository,
    SqlAlchemyCoverLetterRepository,
    SqlAlchemyFilterPresetRepository,
    SqlAlchemyIngestionRunRepository,
    SqlAlchemyInterviewRepository,
    SqlAlchemyJobNoteRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyOfferRepository,
    SqlAlchemyPortfolioRepository,
    SqlAlchemyProfileFactRepository,
    SqlAlchemyResumeRepository,
    SqlAlchemySkillRepository,
    SqlAlchemyTouchpointRepository,
)
from job_tracker_api.services.applications import ApplicationService, ApplicationServiceDeps
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.factory_llm import (
    build_requirement_extractor,
    build_resume_tailoring_drafter,
)
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.github_projects import GithubProjectsService
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resume_tailoring import ResumeTailoringDeps, ResumeTailoringService
from job_tracker_api.services.resumes import ResumeService
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from job_tracker_api.services.skills import SkillService
from job_tracker_api.services.touchpoints import TouchpointService


def _portfolio_repo(session: Session) -> PortfolioRepository:
    return DerivedPortfolioRepository(
        SqlAlchemyPortfolioRepository(session), SqlAlchemySkillRepository(session)
    )


def _application_repo(session: Session) -> ApplicationRepository:
    return SqlAlchemyApplicationRepository(session)


def _resume_repo(session: Session) -> ResumeRepository:
    return DerivedResumeRepository(
        SqlAlchemyResumeRepository(session), SqlAlchemySkillRepository(session)
    )


def build_job_service(session: Session) -> JobService:
    return JobService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _application_repo(session),
        SqlAlchemyJobNoteRepository(session),
    )


def build_application_service(session: Session) -> ApplicationService:
    return ApplicationService(
        ApplicationServiceDeps(
            applications=_application_repo(session),
            jobs=SqlAlchemyJobRepository(session),
            portfolio=_portfolio_repo(session),
            resumes=_resume_repo(session),
            events=SqlAlchemyApplicationEventRepository(session),
        )
    )


def build_interview_service(session: Session) -> InterviewService:
    return InterviewService(
        SqlAlchemyInterviewRepository(session),
        _application_repo(session),
        SqlAlchemyJobRepository(session),
    )


def build_touchpoint_service(session: Session) -> TouchpointService:
    return TouchpointService(
        SqlAlchemyTouchpointRepository(session),
        SqlAlchemyContactRepository(session),
        _application_repo(session),
        _resume_repo(session),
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


def build_salary_benchmark_service(session: Session) -> SalaryBenchmarkService:
    return SalaryBenchmarkService(
        SqlAlchemyJobRepository(session),
        _application_repo(session),
        fx=OpenErApiFxRateProvider(),
    )


def build_skill_service(session: Session) -> SkillService:
    return SkillService(SqlAlchemySkillRepository(session), _resume_repo(session))


def build_filter_preset_service(session: Session) -> FilterPresetService:
    return FilterPresetService(SqlAlchemyFilterPresetRepository(session))


def build_export_service(session: Session) -> ExportService:
    return ExportService(_application_repo(session), SqlAlchemyJobRepository(session))


def build_profile_fact_service(session: Session) -> ProfileFactService:
    return ProfileFactService(SqlAlchemyProfileFactRepository(session))


def build_resume_tailoring_service(session: Session, settings: Settings) -> ResumeTailoringService:
    return ResumeTailoringService(
        ResumeTailoringDeps(
            match=build_match_service(session),
            resumes=_resume_repo(session),
            applications=_application_repo(session),
            jobs=SqlAlchemyJobRepository(session),
            events=SqlAlchemyApplicationEventRepository(session),
            drafter=build_resume_tailoring_drafter(session, settings),
        )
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
        IngestionDeps(
            jobs=SqlAlchemyJobRepository(session),
            runs=SqlAlchemyIngestionRunRepository(session),
            portfolio=_portfolio_repo(session),
            fetchers=build_fetchers(
                http,
                live=settings.ingestion_live_fetch,
                tuning=FetcherTuning(
                    greenhouse_boards=settings.greenhouse_boards,
                    lever_companies=settings.lever_companies,
                    ashby_orgs=settings.ashby_orgs,
                    google_jobs_api_key=settings.ingestion_google_jobs_api_key.get_secret_value(),
                    google_jobs_query=settings.ingestion_google_jobs_query,
                    google_jobs_location=settings.ingestion_google_jobs_location,
                    google_jobs_gl=settings.ingestion_google_jobs_gl,
                    google_jobs_match_query=settings.ingestion_google_jobs_match_query,
                    empregos_keywords=settings.empregos_keywords,
                    solides_profile_context=settings.ingestion_solides_profile_context,
                    solides_search_queries=settings.solides_search_queries,
                ),
                sources=settings.ingestion_source_set,
            ),
            requirement_extractor=build_requirement_extractor(settings, http=http),
            stale_after_days=settings.ingestion_stale_days,
        )
    )
