"""Resume tailoring request/response schemas (ADR 0035)."""

from __future__ import annotations

from job_tracker_api.api.schemas.common import ApiModel
from job_tracker_api.api.schemas.matching import RequirementMatchSchema
from job_tracker_api.api.schemas.resumes import ResumeDocument
from job_tracker_api.domain.resume_tailoring import TailoringGuidance


class TailoringSuggestionsResponse(ApiModel):
    """Deterministic guidance derived from the runtime match — no LLM."""

    missing_terms: tuple[str, ...]
    unmet_requirements: tuple[RequirementMatchSchema, ...]
    suggested_skill_terms: tuple[str, ...]
    guidance: tuple[TailoringGuidance, ...]


class TailoredResumeResponse(ApiModel):
    """Dry-run LLM rewrite: preview only, persisted via PUT /resume."""

    document: ResumeDocument
    suggestions: TailoringSuggestionsResponse
    guard: dict[str, object]
    meta: dict[str, object]
    llm_enabled: bool
