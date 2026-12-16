"""Application tracking endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from job_tracker_api.api.dependencies import (
    get_application_service,
    get_resume_service,
    require_api_key,
)
from job_tracker_api.api.query_params import (
    ApplicationFiltersDep,
    PageParamsDep,
)
from job_tracker_api.api.routes.resumes import document_to_content, resume_to_response
from job_tracker_api.api.schemas import (
    ApplicationCreate,
    ApplicationEventListResponse,
    ApplicationEventResponse,
    ApplicationListResponse,
    ApplicationPatch,
    ApplicationResponse,
    ResumeDocument,
    ResumeResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.applications import (
    ApplicationDraft,
)
from job_tracker_api.domain.applications import (
    ApplicationPatch as DomainApplicationPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ApplicationId,
    JobId,
)
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.resumes import ResumeService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ApplicationServiceDep = Annotated[ApplicationService, Depends(get_application_service)]
ResumeServiceDep = Annotated[ResumeService, Depends(get_resume_service)]

ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


@router.get(
    "/api/applications",
    response_model=ApplicationListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_applications(
    service: ApplicationServiceDep,
    page: PageParamsDep,
    filters: ApplicationFiltersDep,
) -> ApplicationListResponse:
    apps, total = service.list_applications(filters=filters, limit=page.limit, offset=page.offset)
    return ApplicationListResponse(
        applications=[ApplicationResponse.model_validate(app) for app in apps],
        total=total,
    )


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# created resources into path-param operations instead of guessing IDs.
_APPLICATION_CREATE_LINKS = {
    "responses": {
        "201": {
            "links": {
                "AttachContact": {
                    "operationId": (
                        "attach_contact_api_applications__application_id__contacts__contact_id__post"
                    ),
                    "parameters": {"application_id": "$response.body#/id"},
                },
                "CreateOffer": {
                    "operationId": "create_offer_api_applications__application_id__offers_post",
                    "parameters": {"application_id": "$response.body#/id"},
                },
                "ListApplicationContacts": {
                    "operationId": (
                        "list_application_contacts_api_applications__application_id__contacts_get"
                    ),
                    "parameters": {"application_id": "$response.body#/id"},
                },
                "EnqueueApply": {
                    "operationId": ("enqueue_apply_api_applications__application_id__apply_post"),
                    "parameters": {"application_id": "$response.body#/id"},
                },
                "TailorResume": {
                    "operationId": (
                        "tailor_resume_api_applications__application_id__resume_tailor_post"
                    ),
                    "parameters": {"application_id": "$response.body#/id"},
                },
            }
        }
    }
}


@router.post(
    "/api/applications",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_APPLICATION_CREATE_LINKS,
)
def create_application(
    body: ApplicationCreate, service: ApplicationServiceDep
) -> ApplicationResponse:
    draft = ApplicationDraft(
        job_id=JobId(body.job_id),
        status=body.status,
        notes=body.notes,
        applied_at=body.applied_at,
        follow_up_at=body.follow_up_at,
        tags=tuple(body.tags) if body.tags is not None else (),
    )
    return ApplicationResponse.model_validate(service.create_application(draft))


@router.get(
    "/api/applications/{application_id:int}",
    response_model=ApplicationResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_application(
    application_id: ApplicationIdPath, service: ApplicationServiceDep
) -> ApplicationResponse:
    return ApplicationResponse.model_validate(
        service.get_application(ApplicationId(application_id))
    )


@router.patch(
    "/api/applications/{application_id:int}",
    response_model=ApplicationResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_application(
    application_id: ApplicationIdPath, body: ApplicationPatch, service: ApplicationServiceDep
) -> ApplicationResponse:
    data = {name: getattr(body, name) for name in body.model_fields_set}
    tags = data.pop("tags", None)
    clear_follow_up = "follow_up_at" in data and data["follow_up_at"] is None
    if clear_follow_up:
        data.pop("follow_up_at")
    patch = DomainApplicationPatch(
        **data,
        tags=tuple(tags) if tags is not None else None,
        clear_follow_up=clear_follow_up,
    )
    return ApplicationResponse.model_validate(
        service.update_application(ApplicationId(application_id), patch)
    )


@router.get(
    "/api/applications/{application_id:int}/events",
    response_model=ApplicationEventListResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def list_application_events(
    application_id: ApplicationIdPath,
    service: ApplicationServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> ApplicationEventListResponse:
    events, total = service.list_events(ApplicationId(application_id), limit=limit, offset=offset)
    return ApplicationEventListResponse(
        events=[ApplicationEventResponse.model_validate(event) for event in events],
        total=total,
    )


@router.get(
    "/api/applications/{application_id:int}/resume",
    response_model=ResumeResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_application_resume(
    application_id: ApplicationIdPath, service: ResumeServiceDep
) -> ResumeResponse:
    return resume_to_response(service.get_for_application(ApplicationId(application_id)))


@router.put(
    "/api/applications/{application_id:int}/resume",
    response_model=ResumeResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
)
def put_application_resume(
    application_id: ApplicationIdPath, body: ResumeDocument, service: ResumeServiceDep
) -> ResumeResponse:
    return resume_to_response(
        service.put_for_application(ApplicationId(application_id), document_to_content(body))
    )
