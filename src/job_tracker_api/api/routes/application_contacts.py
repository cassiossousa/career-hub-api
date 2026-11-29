"""Application <-> contact link routes (attach/detach/list)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_contact_service, require_api_key
from job_tracker_api.api.schemas import (
    ApplicationContactResponse,
    ContactResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    ApplicationId,
    ContactId,
)
from job_tracker_api.services.contacts import ContactService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ContactServiceDep = Annotated[ContactService, Depends(get_contact_service)]

ContactIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


# The list response is a bare array of {applicationId, contact:{id}, ...};
# element 0 supplies BOTH ids the attach/detach path params need.
_LIST_CONTACTS_LINKS = {
    "responses": {
        "200": {
            "links": {
                "AttachContact": {
                    "operationId": (
                        "attach_contact_api_applications__application_id__contacts__contact_id__post"
                    ),
                    "parameters": {
                        "application_id": "$response.body#/0/applicationId",
                        "contact_id": "$response.body#/0/contact/id",
                    },
                },
                "DetachContact": {
                    "operationId": (
                        "detach_contact_api_applications__application_id__contacts__contact_id__delete"
                    ),
                    "parameters": {
                        "application_id": "$response.body#/0/applicationId",
                        "contact_id": "$response.body#/0/contact/id",
                    },
                },
            }
        }
    }
}


@router.get(
    "/api/applications/{application_id:int}/contacts",
    response_model=list[ApplicationContactResponse],
    responses=error_response_docs(401, 404, 422, 500),
    openapi_extra=_LIST_CONTACTS_LINKS,
)
def list_application_contacts(
    application_id: ApplicationIdPath, service: ContactServiceDep
) -> list[ApplicationContactResponse]:
    pairs = service.list_for_application(ApplicationId(application_id))
    return [
        ApplicationContactResponse(
            application_id=application_id,
            contact=ContactResponse.model_validate(contact),
            is_primary=is_primary,
        )
        for contact, is_primary in pairs
    ]


_ATTACH_RESPONSE_LINKS = {
    "responses": {
        "201": {
            "links": {
                "DetachContact": {
                    "operationId": (
                        "detach_contact_api_applications__application_id__contacts__contact_id__delete"
                    ),
                    "parameters": {
                        "application_id": "$response.body#/applicationId",
                        "contact_id": "$response.body#/contact/id",
                    },
                },
            }
        }
    }
}


@router.post(
    "/api/applications/{application_id:int}/contacts/{contact_id:int}",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationContactResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
    openapi_extra=_ATTACH_RESPONSE_LINKS,
)
def attach_contact(
    application_id: ApplicationIdPath,
    contact_id: ContactIdPath,
    service: ContactServiceDep,
    primary: Annotated[bool, Query()] = False,
) -> ApplicationContactResponse:
    app_id = ApplicationId(application_id)
    cid = ContactId(contact_id)
    service.attach(app_id, cid, primary=primary)
    pairs = service.list_for_application(app_id)
    for contact, is_primary in pairs:
        if contact.id == cid:
            return ApplicationContactResponse(
                application_id=application_id,
                contact=ContactResponse.model_validate(contact),
                is_primary=is_primary,
            )
    raise RuntimeError("attached contact missing from link list")


@router.delete(
    "/api/applications/{application_id:int}/contacts/{contact_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def detach_contact(
    application_id: ApplicationIdPath,
    contact_id: ContactIdPath,
    service: ContactServiceDep,
) -> Response:
    service.detach(ApplicationId(application_id), ContactId(contact_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
