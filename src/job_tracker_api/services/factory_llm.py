"""LLM-backed service builders: gateways, drafters, token budgets.

Split from ``factory`` to keep modules under the length cap; the plain
service builders stay there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.requirement_extract import RequirementExtractor
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.llm import OpenAiCompatibleLlmGateway
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.requirement_extract_llm import LlmRequirementExtractor
from job_tracker_api.services.resume_tailoring_llm import ResumeTailoringDrafter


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


def build_requirement_extractor(
    settings: Settings, *, http: PoliteHttpClient | None = None
) -> RequirementExtractor | None:
    """LLM requirement extractor when fully configured AND opted in."""
    if not (llm_configured(settings) and settings.llm_requirement_extraction_enabled):
        return None
    client = http if http is not None else PoliteHttpClient()
    gateway = OpenAiCompatibleLlmGateway(
        client,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
    )
    return LlmRequirementExtractor(
        gateway,
        model=settings.llm_model,
        monthly_token_budget=settings.llm_monthly_token_budget,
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
