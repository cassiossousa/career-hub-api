"""Interaction routes: log of recruiter conversations/interviews."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_interaction_service, require_api_key
from job_tracker_api.api.patch_fields import apply_patch_clears
from job_tracker_api.api.schemas import (
    InteractionCreate,
    InteractionListResponse,
    InteractionPatch,
    InteractionResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.interactions import (
    InteractionChannel,
    InteractionDraft,
    InteractionKind,
    InteractionOutcome,
    InteractionQuery,
    InteractionSort,
)
from job_tracker_api.domain.interactions import (
    InteractionPatch as DomainInteractionPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    ContactId,
    InteractionId,
    ResumeId,
)
from job_tracker_api.services.interactions import InteractionService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

InteractionServiceDep = Annotated[InteractionService, Depends(get_interaction_service)]

InteractionIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]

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


@router.get(
    "/api/interactions",
    response_model=InteractionListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_interactions(
    service: InteractionServiceDep,
    kind: Annotated[InteractionKind | None, Query()] = None,
    channel: Annotated[InteractionChannel | None, Query()] = None,
    outcome: Annotated[InteractionOutcome | None, Query()] = None,
    contact_id: Annotated[int | None, Query(alias="contactId", ge=1, le=BIGINT_MAX)] = None,
    application_id: Annotated[int | None, Query(alias="applicationId", ge=1, le=BIGINT_MAX)] = None,
    occurred_from: Annotated[date | None, Query(alias="from")] = None,
    occurred_to: Annotated[date | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[InteractionSort, Query()] = InteractionSort.OCCURRED_DESC,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> InteractionListResponse:
    query = InteractionQuery(
        kind=kind,
        channel=channel,
        outcome=outcome,
        contact_id=ContactId(contact_id) if contact_id is not None else None,
        application_id=(ApplicationId(application_id) if application_id is not None else None),
        occurred_from=occurred_from,
        occurred_to=occurred_to,
        q=q,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    interactions, total = service.list_interactions(query)
    return InteractionListResponse(
        interactions=[InteractionResponse.model_validate(i) for i in interactions],
        total=total,
    )


@router.post(
    "/api/interactions",
    status_code=status.HTTP_201_CREATED,
    response_model=InteractionResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def create_interaction(
    body: InteractionCreate, service: InteractionServiceDep
) -> InteractionResponse:
    draft = InteractionDraft(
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
    return InteractionResponse.model_validate(service.create_interaction(draft))


@router.get(
    "/api/interactions/{interaction_id:int}",
    response_model=InteractionResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_interaction(
    interaction_id: InteractionIdPath, service: InteractionServiceDep
) -> InteractionResponse:
    return InteractionResponse.model_validate(
        service.get_interaction(InteractionId(interaction_id))
    )


@router.patch(
    "/api/interactions/{interaction_id:int}",
    response_model=InteractionResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_interaction(
    interaction_id: InteractionIdPath, body: InteractionPatch, service: InteractionServiceDep
) -> InteractionResponse:
    data = {name: getattr(body, name) for name in body.model_fields_set}
    apply_patch_clears(data, null_clears=_NULL_CLEAR_FLAGS, blank_fields=_BLANK_CLEAR_FIELDS)
    patch = DomainInteractionPatch(**data)
    return InteractionResponse.model_validate(
        service.update_interaction(InteractionId(interaction_id), patch)
    )


@router.delete(
    "/api/interactions/{interaction_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_interaction(
    interaction_id: InteractionIdPath, service: InteractionServiceDep
) -> Response:
    service.delete_interaction(InteractionId(interaction_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
