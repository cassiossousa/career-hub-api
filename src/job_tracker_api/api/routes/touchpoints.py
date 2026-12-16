"""Touchpoint routes: log of recruiter conversations/interviews."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import BeforeValidator

from job_tracker_api.api.dependencies import get_touchpoint_service, require_api_key
from job_tracker_api.api.patch_fields import apply_patch_clears
from job_tracker_api.api.schemas import (
    TouchpointCreate,
    TouchpointListResponse,
    TouchpointPatch,
    TouchpointResponse,
    error_response_docs,
)
from job_tracker_api.api.schemas.common import iso_date
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.touchpoint_patch import TouchpointPatch as DomainTouchpointPatch
from job_tracker_api.domain.touchpoint_query import TouchpointQuery
from job_tracker_api.domain.touchpoints import (
    TouchpointChannel,
    TouchpointDraft,
    TouchpointKind,
    TouchpointOutcome,
    TouchpointSort,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    ContactId,
    ResumeId,
    TouchpointId,
)
from job_tracker_api.services.touchpoints import TouchpointService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

TouchpointServiceDep = Annotated[TouchpointService, Depends(get_touchpoint_service)]

TouchpointIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]

# Pydantic lax-mode ``date`` accepts numeric strings as unix timestamps
# (``to=0`` -> 1970-01-01); the ISO gate rejects them before coercion.
_IsoDate = Annotated[date, BeforeValidator(iso_date)]

# Non-text nullables clear only on explicit JSON null; free-text fields also
# clear on blank strings (``apply_patch_clears`` blank_fields covers both).
_NULL_CLEAR_FLAGS = {
    "occurred_at": "clear_occurred_at",
    "channel": "clear_channel",
    "outcome": "clear_outcome",
    "contact_id": "clear_contact_id",
    "application_id": "clear_application_id",
    "salary_min": "clear_salary_min",
    "salary_max": "clear_salary_max",
    "resume_kind": "clear_resume_kind",
    "resume_id": "clear_resume_id",
}
_BLANK_CLEAR_FIELDS = (
    "company",
    "role",
    "salary_currency",
    "resume_ref",
    "notes",
    "transcript",
)


@dataclass(frozen=True, slots=True)
class TouchpointFilterParams:
    kind: TouchpointKind | None
    channel: TouchpointChannel | None
    outcome: TouchpointOutcome | None
    contact_id: int | None


@dataclass(frozen=True, slots=True)
class TouchpointScopeParams:
    application_id: int | None
    occurred_from: date | None
    occurred_to: date | None
    q: str | None


@dataclass(frozen=True, slots=True)
class TouchpointPageParams:
    sort: TouchpointSort
    limit: int
    offset: int


def _touchpoint_filters(
    kind: TouchpointKind | None = None,
    channel: TouchpointChannel | None = None,
    outcome: TouchpointOutcome | None = None,
    contact_id: Annotated[int | None, Query(alias="contactId", ge=1, le=BIGINT_MAX)] = None,
) -> TouchpointFilterParams:
    return TouchpointFilterParams(kind, channel, outcome, contact_id)


def _touchpoint_scope(
    application_id: Annotated[int | None, Query(alias="applicationId", ge=1, le=BIGINT_MAX)] = None,
    occurred_from: Annotated[_IsoDate | None, Query(alias="from")] = None,
    occurred_to: Annotated[_IsoDate | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> TouchpointScopeParams:
    return TouchpointScopeParams(application_id, occurred_from, occurred_to, q)


def _touchpoint_page(
    sort: TouchpointSort = TouchpointSort.OCCURRED_DESC,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> TouchpointPageParams:
    return TouchpointPageParams(sort, limit, offset)


TouchpointFilterParamsDep = Annotated[TouchpointFilterParams, Depends(_touchpoint_filters)]
TouchpointScopeParamsDep = Annotated[TouchpointScopeParams, Depends(_touchpoint_scope)]
TouchpointPageParamsDep = Annotated[TouchpointPageParams, Depends(_touchpoint_page)]


@router.get(
    "/api/touchpoints",
    response_model=TouchpointListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_touchpoints(
    service: TouchpointServiceDep,
    filters: TouchpointFilterParamsDep,
    scope: TouchpointScopeParamsDep,
    page: TouchpointPageParamsDep,
) -> TouchpointListResponse:
    query = TouchpointQuery(
        kind=filters.kind,
        channel=filters.channel,
        outcome=filters.outcome,
        contact_id=ContactId(filters.contact_id) if filters.contact_id is not None else None,
        application_id=(
            ApplicationId(scope.application_id) if scope.application_id is not None else None
        ),
        occurred_from=scope.occurred_from,
        occurred_to=scope.occurred_to,
        q=scope.q,
        sort=page.sort,
        limit=page.limit,
        offset=page.offset,
    )
    touchpoints, total = service.list_touchpoints(query)
    return TouchpointListResponse(
        touchpoints=[TouchpointResponse.model_validate(i) for i in touchpoints],
        total=total,
    )


@router.post(
    "/api/touchpoints",
    status_code=status.HTTP_201_CREATED,
    response_model=TouchpointResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def create_touchpoint(body: TouchpointCreate, service: TouchpointServiceDep) -> TouchpointResponse:
    draft = TouchpointDraft(
        occurred_on=body.occurred_on,
        occurred_at=body.occurred_at,
        kind=body.kind,
        channel=body.channel,
        outcome=body.outcome,
        contact_id=ContactId(body.contact_id) if body.contact_id is not None else None,
        application_id=(
            ApplicationId(body.application_id) if body.application_id is not None else None
        ),
        company=body.company,
        role=body.role,
        salary_min=body.salary_min,
        salary_max=body.salary_max,
        salary_currency=body.salary_currency,
        resume_kind=body.resume_kind,
        resume_ref=body.resume_ref,
        resume_id=ResumeId(body.resume_id) if body.resume_id is not None else None,
        notes=body.notes,
        transcript=body.transcript,
        tags=tuple(body.tags) if body.tags is not None else (),
    )
    return TouchpointResponse.model_validate(service.create_touchpoint(draft))


@router.get(
    "/api/touchpoints/{touchpoint_id:int}",
    response_model=TouchpointResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_touchpoint(
    touchpoint_id: TouchpointIdPath, service: TouchpointServiceDep
) -> TouchpointResponse:
    return TouchpointResponse.model_validate(service.get_touchpoint(TouchpointId(touchpoint_id)))


@router.patch(
    "/api/touchpoints/{touchpoint_id:int}",
    response_model=TouchpointResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_touchpoint(
    touchpoint_id: TouchpointIdPath, body: TouchpointPatch, service: TouchpointServiceDep
) -> TouchpointResponse:
    data = {name: getattr(body, name) for name in body.model_fields_set}
    apply_patch_clears(data, null_clears=_NULL_CLEAR_FLAGS, blank_fields=_BLANK_CLEAR_FIELDS)
    patch = DomainTouchpointPatch(**data)
    return TouchpointResponse.model_validate(
        service.update_touchpoint(TouchpointId(touchpoint_id), patch)
    )


@router.delete(
    "/api/touchpoints/{touchpoint_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_touchpoint(touchpoint_id: TouchpointIdPath, service: TouchpointServiceDep) -> Response:
    service.delete_touchpoint(TouchpointId(touchpoint_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
