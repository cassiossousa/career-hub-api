"""Service construction helpers: wire repositories into services per request."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.apply_forms import AtsGateway
from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.ingestion_fetchers import build_fetchers
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.llm import OpenAiCompatibleLlmGateway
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
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from job_tracker_api.services.apply_processor import ApplyRunProcessor
from job_tracker_api.services.apply_runs import ApplyRunService
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.ingestion import IngestionService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resume_tailoring import ResumeTailoringService
from job_tracker_api.services.resume_tailoring_llm import ResumeTailoringDrafter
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


def llm_configured(settings: Settings) -> bool:
    """True when every LLM setting needed for drafting is present."""
    return bool(
        settings.llm_base_url
        and settings.llm_api_key.get_secret_value()
        and settings.llm_model
        and settings.llm_monthly_token_budget > 0
    )


def build_llm_answer_drafter(
    session: Session, settings: Settings, *, http: PoliteHttpClient | None = None
) -> ApplyCoverLetterDrafter | None:
    """LLM drafter when fully configured; ``http`` lets the worker share its client."""
    if not llm_configured(settings):
        return None
    client = http if http is not None else PoliteHttpClient()
    gateway = OpenAiCompatibleLlmGateway(
        client,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
    )
    return build_apply_answer_drafter(
        session,
        llm=gateway,
        model=settings.llm_model,
        monthly_token_budget=settings.llm_monthly_token_budget,
    )


def build_resume_tailoring_drafter(
    session: Session, settings: Settings, *, http: PoliteHttpClient | None = None
) -> ResumeTailoringDrafter | None:
    """Resume-tailoring LLM drafter; requires llm_* config AND the opt-in flag."""
    if not (llm_configured(settings) and settings.llm_resume_tailoring_enabled):
        return None
    client = http if http is not None else PoliteHttpClient()
    gateway = OpenAiCompatibleLlmGateway(
        client,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
    )
    return ResumeTailoringDrafter(
        gateway,
        SqlAlchemyApplicationEventRepository(session),
        model=settings.llm_model,
        monthly_token_budget=settings.llm_monthly_token_budget,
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


def build_apply_answer_drafter(
    session: Session, *, llm: LlmGateway, model: str, monthly_token_budget: int
) -> ApplyCoverLetterDrafter:
    return ApplyCoverLetterDrafter(
        llm,
        SqlAlchemyApplicationEventRepository(session),
        model=model,
        monthly_token_budget=monthly_token_budget,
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


def build_ingestion_service(
    session: Session,
    *,
    live_fetch: bool = True,
    greenhouse_boards: tuple[str, ...] = (),
    lever_companies: tuple[str, ...] = (),
) -> IngestionService:
    http = PoliteHttpClient()
    return IngestionService(
        SqlAlchemyJobRepository(session),
        SqlAlchemyIngestionRunRepository(session),
        _portfolio_repo(session),
        build_fetchers(
            http,
            live=live_fetch,
            greenhouse_boards=greenhouse_boards,
            lever_companies=lever_companies,
        ),
    )
