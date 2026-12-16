"""Contact request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from job_tracker_api.api.schemas.common import ApiModel
from job_tracker_api.domain.contacts import (
    CONTACT_FIELD_MAX_LENGTH,
    CONTACT_NAME_MAX_LENGTH,
    CONTACT_NOTES_MAX_LENGTH,
)

_NAME_FIELD = Field(max_length=CONTACT_NAME_MAX_LENGTH)
_NAME_OPTIONAL_FIELD = Field(default=None, max_length=CONTACT_NAME_MAX_LENGTH)
_SHORT_FIELD = Field(default=None, max_length=CONTACT_FIELD_MAX_LENGTH)
_NOTES_FIELD = Field(default=None, max_length=CONTACT_NOTES_MAX_LENGTH)


class ContactCreate(ApiModel):
    name: str = _NAME_FIELD
    role: str | None = _SHORT_FIELD
    email: str | None = _SHORT_FIELD
    phone: str | None = _SHORT_FIELD
    linkedin_url: str | None = _SHORT_FIELD
    company: str | None = _SHORT_FIELD
    notes: str | None = _NOTES_FIELD


class ContactPatch(ApiModel):
    name: str | None = _NAME_OPTIONAL_FIELD
    role: str | None = _SHORT_FIELD
    email: str | None = _SHORT_FIELD
    phone: str | None = _SHORT_FIELD
    linkedin_url: str | None = _SHORT_FIELD
    company: str | None = _SHORT_FIELD
    notes: str | None = _NOTES_FIELD


class ContactResponse(ApiModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    linkedin_url: str | None
    company: str | None
    role: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ContactListResponse(ApiModel):
    contacts: list[ContactResponse]
    total: int


class ApplicationContactResponse(ApiModel):
    application_id: int
    contact: ContactResponse
    is_primary: bool
