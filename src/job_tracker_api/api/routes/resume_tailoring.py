"""Resume tailoring endpoints: deterministic suggestions + dry-run LLM drafts.

Nothing here persists resume content — a tailored draft is previewed and
the human saves it through the existing ``PUT /resume`` path (ADR 0035).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from job_tracker_api.api.dependencies import get_resume_tailoring_service, require_api_key
from job_tracker_api.api.schemas import (
    ResumeDocument,
    TailoredResumeResponse,
    TailoringSuggestionsResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.resume_tailoring import TailoringSuggestions
from job_tracker_api.domain.validation import BIGINT_MAX, ApplicationId
from job_tracker_api.services.resume_tailoring import ResumeTailoringService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

TailoringServiceDep = Annotated[ResumeTailoringService, Depends(get_resume_tailoring_service)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def _suggestions_response(suggestions: TailoringSuggestions) -> TailoringSuggestionsResponse:
    return TailoringSuggestionsResponse.model_validate(suggestions)


@router.get(
    "/api/applications/{application_id:int}/tailoring",
    response_model=TailoringSuggestionsResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_tailoring_suggestions(
    application_id: ApplicationIdPath, service: TailoringServiceDep
) -> TailoringSuggestionsResponse:
    return _suggestions_response(service.suggestions(ApplicationId(application_id)))


@router.post(
    "/api/applications/{application_id:int}/resume/tailor",
    response_model=TailoredResumeResponse,
    responses=error_response_docs(401, 404, 409, 422, 500),
)
def tailor_resume(
    application_id: ApplicationIdPath, service: TailoringServiceDep
) -> TailoredResumeResponse:
    draft = service.tailor(ApplicationId(application_id))
    return TailoredResumeResponse(
        document=ResumeDocument.model_validate(draft.document.to_dict()),
        suggestions=_suggestions_response(draft.suggestions),
        guard=dict(draft.guard),
        meta=dict(draft.meta),
        llm_enabled=service.llm_enabled,
    )
