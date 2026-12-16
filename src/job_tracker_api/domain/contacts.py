"""Contact domain types: recruiter/interviewer directory + application links.

Contacts are global (reusable across applications); ``application_contacts``
is the join with at most one ``is_primary`` row per application, enforced by
a partial unique index and by the service demoting the previous primary.
See ``.agents/context/0018-contacts.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    DuplicateJobError,
    clean_optional_text,
    clean_text,
)

CONTACT_NAME_MAX_LENGTH = 200
CONTACT_FIELD_MAX_LENGTH = 300
CONTACT_NOTES_MAX_LENGTH = 2000
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
URL_PATTERN = re.compile(r"^https?://\S+$")


class ContactNotFoundError(LookupError):
    """Raised when a referenced contact does not exist."""


class ContactAlreadyLinkedError(DuplicateJobError):
    """Raised when attaching a contact already linked to the application."""


def _clean_email(value: str | None) -> str | None:
    cleaned = clean_optional_text(value, field="email", max_length=CONTACT_FIELD_MAX_LENGTH)
    if cleaned is not None and not EMAIL_PATTERN.match(cleaned):
        raise DomainValidationError("email must be a valid email address")
    return cleaned


def _clean_url(value: str | None, *, field: str) -> str | None:
    cleaned = clean_optional_text(value, field=field, max_length=CONTACT_FIELD_MAX_LENGTH)
    if cleaned is not None and not URL_PATTERN.match(cleaned):
        raise DomainValidationError(f"{field} must be an http(s) URL")
    return cleaned


def _clean_short_text(value: str | None, *, field: str) -> str | None:
    return clean_optional_text(value, field=field, max_length=CONTACT_FIELD_MAX_LENGTH)


@dataclass(frozen=True, slots=True)
class ContactDraft:
    """Validated input for creating a contact."""

    name: str
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    company: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "name",
            clean_text(self.name, field="name", max_length=CONTACT_NAME_MAX_LENGTH),
        )
        object.__setattr__(self, "role", _clean_short_text(self.role, field="role"))
        object.__setattr__(self, "email", _clean_email(self.email))
        object.__setattr__(self, "phone", _clean_short_text(self.phone, field="phone"))
        object.__setattr__(
            self, "linkedin_url", _clean_url(self.linkedin_url, field="linkedin_url")
        )
        object.__setattr__(self, "company", _clean_short_text(self.company, field="company"))
        object.__setattr__(
            self,
            "notes",
            clean_optional_text(self.notes, field="notes", max_length=CONTACT_NOTES_MAX_LENGTH),
        )


@dataclass(frozen=True, slots=True)
class ContactPatch:
    """Partial update for a contact; ``None`` means unchanged.

    Nullable columns clear via the matching ``clear_*`` flag (set by the
    route on explicit JSON null), mirroring ``InterviewPatch``.
    """

    name: str | None = None
    role: str | None = None
    clear_role: bool = False
    email: str | None = None
    clear_email: bool = False
    phone: str | None = None
    clear_phone: bool = False
    linkedin_url: str | None = None
    clear_linkedin_url: bool = False
    company: str | None = None
    clear_company: bool = False
    notes: str | None = None
    clear_notes: bool = False

    def __post_init__(self) -> None:
        _check_clears(self)
        _clean_identity_fields(self)
        _clean_detail_fields(self)


def _clean_identity_fields(patch: ContactPatch) -> None:
    if patch.name is not None:
        object.__setattr__(
            patch,
            "name",
            clean_text(patch.name, field="name", max_length=CONTACT_NAME_MAX_LENGTH),
        )
    if patch.role is not None:
        object.__setattr__(patch, "role", _clean_short_text(patch.role, field="role"))
    if patch.email is not None:
        object.__setattr__(patch, "email", _clean_email(patch.email))


def _clean_detail_fields(patch: ContactPatch) -> None:
    if patch.phone is not None:
        object.__setattr__(patch, "phone", _clean_short_text(patch.phone, field="phone"))
    if patch.linkedin_url is not None:
        object.__setattr__(
            patch, "linkedin_url", _clean_url(patch.linkedin_url, field="linkedin_url")
        )
    if patch.company is not None:
        object.__setattr__(patch, "company", _clean_short_text(patch.company, field="company"))
    if patch.notes is not None:
        object.__setattr__(
            patch,
            "notes",
            clean_optional_text(patch.notes, field="notes", max_length=CONTACT_NOTES_MAX_LENGTH),
        )


def _check_clears(patch: ContactPatch) -> None:
    for flag, value, field in (
        (patch.clear_role, patch.role, "role"),
        (patch.clear_email, patch.email, "email"),
        (patch.clear_phone, patch.phone, "phone"),
        (patch.clear_linkedin_url, patch.linkedin_url, "linkedin_url"),
        (patch.clear_company, patch.company, "company"),
        (patch.clear_notes, patch.notes, "notes"),
    ):
        if flag and value is not None:
            raise DomainValidationError(f"clear flag cannot be combined with {field}")


@dataclass(frozen=True, slots=True)
class Contact:
    """Persisted contact."""

    id: ContactId
    name: str
    role: str | None
    email: str | None
    phone: str | None
    linkedin_url: str | None
    company: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ContactRepository(Protocol):
    """Persistence contract for the contact directory."""

    def list_all(self, *, limit: int, offset: int) -> tuple[list[Contact], int]:
        """Return contacts ordered by name, with total count."""
        ...

    def get(self, contact_id: ContactId) -> Contact | None:
        """Return a single contact by id, or None."""
        ...

    def add(self, draft: ContactDraft) -> Contact:
        """Persist a validated draft and return the stored contact."""
        ...

    def update(self, contact_id: ContactId, patch: ContactPatch) -> Contact | None:
        """Apply a partial update and return the updated contact, or None."""
        ...

    def delete(self, contact_id: ContactId) -> bool:
        """Delete a contact; return False when it does not exist."""
        ...


class ApplicationContactRepository(Protocol):
    """Persistence contract for application↔contact links."""

    def list_for_application(self, application_id: ApplicationId) -> list[tuple[Contact, bool]]:
        """Return (contact, is_primary) pairs for an application."""
        ...

    def attach(
        self, application_id: ApplicationId, contact_id: ContactId, *, primary: bool
    ) -> None:
        """Link a contact to an application; ``primary`` demotes others."""
        ...

    def detach(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        """Remove a link; return False when it does not exist."""
        ...

    def is_linked(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        """Return True when the link exists."""
        ...
