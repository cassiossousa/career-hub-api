"""Interview scheduling routes + iCalendar feed."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import BeforeValidator

from job_tracker_api.api.dependencies import get_interview_service, require_api_key
from job_tracker_api.api.schemas import (
    InterviewCreate,
    InterviewListResponse,
    InterviewPatch,
    InterviewResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.interviews import (
    InterviewDraft,
)
from job_tracker_api.domain.interviews import (
    InterviewPatch as DomainInterviewPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    DomainValidationError,
    InterviewId,
)
from job_tracker_api.services.interviews import InterviewService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

InterviewServiceDep = Annotated[InterviewService, Depends(get_interview_service)]

ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
InterviewIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def _blank_to_none(value: str | None) -> bool:
    """A provided blank string clears the field, same as explicit null."""
    return value is None or not value.strip()


def _require_aware(value: datetime | None, *, field: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise DomainValidationError(f"{field} must be timezone-aware")
    return value


def _iso_datetime_string(value: object) -> object:
    """Reject non-ISO-8601 input before pydantic coerces unix timestamps."""
    if isinstance(value, str):
        try:
            datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("must be an ISO-8601 datetime") from None
    return value


_IsoDateTime = Annotated[datetime, BeforeValidator(_iso_datetime_string)]


@router.get(
    "/api/applications/{application_id:int}/interviews",
    response_model=InterviewListResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def list_interviews(
    application_id: ApplicationIdPath,
    service: InterviewServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> InterviewListResponse:
    interviews, total = service.list_for_application(
        ApplicationId(application_id), limit=limit, offset=offset
    )
    return InterviewListResponse(
        interviews=[InterviewResponse.model_validate(i) for i in interviews],
        total=total,
    )


@router.post(
    "/api/applications/{application_id:int}/interviews",
    status_code=status.HTTP_201_CREATED,
    response_model=InterviewResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def create_interview(
    application_id: ApplicationIdPath, body: InterviewCreate, service: InterviewServiceDep
) -> InterviewResponse:
    draft = InterviewDraft(
        application_id=ApplicationId(application_id),
        scheduled_at=body.scheduled_at,
        duration_minutes=body.duration_minutes,
        mode=body.mode,
        outcome=body.outcome,
        round_label=body.round_label,
        location=body.location,
        notes=body.notes,
    )
    return InterviewResponse.model_validate(service.create_interview(draft))


@router.get(
    "/api/interviews/{interview_id:int}",
    response_model=InterviewResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_interview(interview_id: InterviewIdPath, service: InterviewServiceDep) -> InterviewResponse:
    return InterviewResponse.model_validate(service.get_interview(InterviewId(interview_id)))


@router.patch(
    "/api/interviews/{interview_id:int}",
    response_model=InterviewResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_interview(
    interview_id: InterviewIdPath, body: InterviewPatch, service: InterviewServiceDep
) -> InterviewResponse:
    fields = body.model_fields_set
    scheduled = body.scheduled_at if "scheduled_at" in fields else None
    patch = DomainInterviewPatch(
        scheduled_at=scheduled,
        duration_minutes=(
            body.duration_minutes
            if "duration_minutes" in fields and body.duration_minutes is not None
            else None
        ),
        clear_duration="duration_minutes" in fields and body.duration_minutes is None,
        mode=body.mode if "mode" in fields else None,
        outcome=body.outcome if "outcome" in fields else None,
        round_label=(
            body.round_label
            if "round_label" in fields and not _blank_to_none(body.round_label)
            else None
        ),
        clear_round_label="round_label" in fields and _blank_to_none(body.round_label),
        location=(
            body.location if "location" in fields and not _blank_to_none(body.location) else None
        ),
        clear_location="location" in fields and _blank_to_none(body.location),
        notes=(body.notes if "notes" in fields and not _blank_to_none(body.notes) else None),
        clear_notes="notes" in fields and _blank_to_none(body.notes),
    )
    return InterviewResponse.model_validate(
        service.update_interview(InterviewId(interview_id), patch)
    )


@router.delete(
    "/api/interviews/{interview_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_interview(interview_id: InterviewIdPath, service: InterviewServiceDep) -> Response:
    service.delete_interview(InterviewId(interview_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/api/calendar.ics",
    response_class=Response,
    responses=error_response_docs(401, 422, 500),
)
def calendar_feed(
    service: InterviewServiceDep,
    start: Annotated[_IsoDateTime | None, Query(alias="from")] = None,
    end: Annotated[_IsoDateTime | None, Query(alias="to")] = None,
) -> Response:
    range_start = _require_aware(start, field="from") or datetime.min.replace(tzinfo=UTC)
    range_end = _require_aware(end, field="to") or datetime.max.replace(tzinfo=UTC)
    if range_start >= range_end:
        raise DomainValidationError("from must be before to")
    ics = service.calendar_feed(range_start, range_end)
    return Response(content=ics, media_type="text/calendar; charset=utf-8")
