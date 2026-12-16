"""Cover letter routes: GET/PUT/DELETE per application."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status

from job_tracker_api.api.dependencies import get_cover_letter_service, require_api_key
from job_tracker_api.api.schemas import (
    CoverLetterResponse,
    CoverLetterUpsert,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.cover_letters import CoverLetterDraft
from job_tracker_api.domain.validation import BIGINT_MAX, ApplicationId
from job_tracker_api.services.cover_letters import CoverLetterService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

CoverLetterServiceDep = Annotated[CoverLetterService, Depends(get_cover_letter_service)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@router.get(
    "/api/applications/{application_id:int}/cover-letter",
    response_model=CoverLetterResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_cover_letter(
    application_id: ApplicationIdPath, service: CoverLetterServiceDep
) -> CoverLetterResponse:
    letter = service.get_letter(ApplicationId(application_id))
    return CoverLetterResponse.model_validate(letter)


@router.put(
    "/api/applications/{application_id:int}/cover-letter",
    response_model=CoverLetterResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def upsert_cover_letter(
    application_id: ApplicationIdPath, body: CoverLetterUpsert, service: CoverLetterServiceDep
) -> CoverLetterResponse:
    draft = CoverLetterDraft(
        application_id=ApplicationId(application_id),
        locale=body.locale,
        subject=body.subject,
        body_text=body.body_text,
    )
    return CoverLetterResponse.model_validate(service.upsert_letter(draft))


@router.delete(
    "/api/applications/{application_id:int}/cover-letter",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_cover_letter(
    application_id: ApplicationIdPath, service: CoverLetterServiceDep
) -> Response:
    service.delete_letter(ApplicationId(application_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
