"""Contact directory + application link routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_contact_service, require_api_key
from job_tracker_api.api.patch_fields import apply_patch_clears
from job_tracker_api.api.schemas import (
    ContactCreate,
    ContactListResponse,
    ContactPatch,
    ContactResponse,
    error_response_docs,
)
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.contacts import (
    ContactDraft,
)
from job_tracker_api.domain.contacts import (
    ContactPatch as DomainContactPatch,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_OFFSET,
    MAX_PAGE_SIZE,
    ContactId,
)
from job_tracker_api.services.contacts import ContactService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ContactServiceDep = Annotated[ContactService, Depends(get_contact_service)]

ContactIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


_BLANK_CLEAR_FIELDS = ("role", "email", "phone", "linkedin_url", "company", "notes")


@router.get(
    "/api/contacts",
    response_model=ContactListResponse,
    responses=error_response_docs(401, 422, 500),
)
def list_contacts(
    service: ContactServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> ContactListResponse:
    contacts, total = service.list_contacts(limit=limit, offset=offset)
    return ContactListResponse(
        contacts=[ContactResponse.model_validate(c) for c in contacts],
        total=total,
    )


# OpenAPI links let contract fuzzers (Schemathesis stateful phase) chain
# created resources into path-param operations instead of guessing IDs.
_CONTACT_CREATE_LINKS = {
    "responses": {
        "201": {
            "links": {
                "GetContact": {
                    "operationId": "get_contact_api_contacts__contact_id__get",
                    "parameters": {"contact_id": "$response.body#/id"},
                },
                "UpdateContact": {
                    "operationId": "update_contact_api_contacts__contact_id__patch",
                    "parameters": {"contact_id": "$response.body#/id"},
                },
                "DeleteContact": {
                    "operationId": "delete_contact_api_contacts__contact_id__delete",
                    "parameters": {"contact_id": "$response.body#/id"},
                },
                "AttachContact": {
                    "operationId": (
                        "attach_contact_api_applications__application_id__contacts__contact_id__post"
                    ),
                    "parameters": {"contact_id": "$response.body#/id"},
                },
            }
        }
    }
}


@router.post(
    "/api/contacts",
    status_code=status.HTTP_201_CREATED,
    response_model=ContactResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
    openapi_extra=_CONTACT_CREATE_LINKS,
)
def create_contact(body: ContactCreate, service: ContactServiceDep) -> ContactResponse:
    draft = ContactDraft(
        name=body.name,
        role=body.role,
        email=body.email,
        phone=body.phone,
        linkedin_url=body.linkedin_url,
        company=body.company,
        notes=body.notes,
    )
    return ContactResponse.model_validate(service.create_contact(draft))


@router.get(
    "/api/contacts/{contact_id:int}",
    response_model=ContactResponse,
    responses=error_response_docs(401, 404, 422, 500),
)
def get_contact(contact_id: ContactIdPath, service: ContactServiceDep) -> ContactResponse:
    return ContactResponse.model_validate(service.get_contact(ContactId(contact_id)))


@router.patch(
    "/api/contacts/{contact_id:int}",
    response_model=ContactResponse,
    responses=error_response_docs(400, 401, 404, 413, 422, 500),
)
def update_contact(
    contact_id: ContactIdPath, body: ContactPatch, service: ContactServiceDep
) -> ContactResponse:
    data = {name: getattr(body, name) for name in body.model_fields_set}
    apply_patch_clears(data, null_clears={}, blank_fields=_BLANK_CLEAR_FIELDS)
    patch = DomainContactPatch(**data)
    return ContactResponse.model_validate(service.update_contact(ContactId(contact_id), patch))


@router.delete(
    "/api/contacts/{contact_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_contact(contact_id: ContactIdPath, service: ContactServiceDep) -> Response:
    service.delete_contact(ContactId(contact_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
