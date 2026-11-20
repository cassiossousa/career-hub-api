"""Contact directory + application link routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from job_tracker_api.api.dependencies import get_contact_service, require_api_key
from job_tracker_api.api.schemas import (
    ApplicationContactResponse,
    ContactCreate,
    ContactListResponse,
    ContactPatch,
    ContactResponse,
    error_response_docs,
)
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
    ApplicationId,
    ContactId,
)
from job_tracker_api.services.contacts import ContactService

router = APIRouter(dependencies=[Depends(require_api_key)])

ContactServiceDep = Annotated[ContactService, Depends(get_contact_service)]

ContactIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
ApplicationIdPath = Annotated[int, Path(ge=1, le=BIGINT_MAX)]


def _blank_to_none(value: str | None) -> bool:
    """A provided blank string clears the field, same as explicit null."""
    return value is None or not value.strip()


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


@router.post(
    "/api/contacts",
    status_code=status.HTTP_201_CREATED,
    response_model=ContactResponse,
    responses=error_response_docs(400, 401, 413, 422, 500),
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
    fields = body.model_fields_set
    patch = DomainContactPatch(
        name=body.name if "name" in fields else None,
        role=body.role if "role" in fields and not _blank_to_none(body.role) else None,
        clear_role="role" in fields and _blank_to_none(body.role),
        email=body.email if "email" in fields and not _blank_to_none(body.email) else None,
        clear_email="email" in fields and _blank_to_none(body.email),
        phone=body.phone if "phone" in fields and not _blank_to_none(body.phone) else None,
        clear_phone="phone" in fields and _blank_to_none(body.phone),
        linkedin_url=(
            body.linkedin_url
            if "linkedin_url" in fields and not _blank_to_none(body.linkedin_url)
            else None
        ),
        clear_linkedin_url=("linkedin_url" in fields and _blank_to_none(body.linkedin_url)),
        company=(
            body.company if "company" in fields and not _blank_to_none(body.company) else None
        ),
        clear_company="company" in fields and _blank_to_none(body.company),
        notes=body.notes if "notes" in fields and not _blank_to_none(body.notes) else None,
        clear_notes="notes" in fields and _blank_to_none(body.notes),
    )
    return ContactResponse.model_validate(service.update_contact(ContactId(contact_id), patch))


@router.delete(
    "/api/contacts/{contact_id:int}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_response_docs(401, 404, 422, 500),
)
def delete_contact(contact_id: ContactIdPath, service: ContactServiceDep) -> Response:
    service.delete_contact(ContactId(contact_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/api/applications/{application_id:int}/contacts",
    response_model=list[ApplicationContactResponse],
    responses=error_response_docs(401, 404, 422, 500),
)
def list_application_contacts(
    application_id: ApplicationIdPath, service: ContactServiceDep
) -> list[ApplicationContactResponse]:
    pairs = service.list_for_application(ApplicationId(application_id))
    return [
        ApplicationContactResponse(
            contact=ContactResponse.model_validate(contact),
            is_primary=is_primary,
        )
        for contact, is_primary in pairs
    ]


@router.post(
    "/api/applications/{application_id:int}/contacts/{contact_id:int}",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationContactResponse,
    responses=error_response_docs(400, 401, 404, 409, 413, 422, 500),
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
