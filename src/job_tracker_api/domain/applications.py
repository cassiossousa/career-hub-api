"""Job application domain types, invariants, and repository protocol."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    PortfolioId,
    clean_optional_text,
    clean_tags,
)


class ApplicationNotFoundError(LookupError):
    """Raised when a referenced application does not exist."""


NOTES_MAX_LENGTH = 2000


class ApplicationStatus(StrEnum):
    SAVED = "saved"
    APPLIED = "applied"
    SCREENING = "screening"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    NO_RESPONSE = "no_response"


class ApplicationFollowUpFilter(StrEnum):
    """List filter over ``follow_up_at``: past-due vs. still upcoming."""

    DUE = "due"
    UPCOMING = "upcoming"


def _require_aware_datetime(value: datetime | None, *, field: str) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise DomainValidationError(f"{field} must be timezone-aware")
    return value


def _coerce_status(value: ApplicationStatus | None) -> ApplicationStatus | None:
    if value is not None and not isinstance(value, ApplicationStatus):
        return ApplicationStatus(value)
    return value


def _coerce_follow_up(value: ApplicationFollowUpFilter | None) -> ApplicationFollowUpFilter | None:
    if value is not None and not isinstance(value, ApplicationFollowUpFilter):
        return ApplicationFollowUpFilter(value)
    return value


def _validate_notes(value: str | None) -> str | None:
    return clean_optional_text(value, field="notes", max_length=NOTES_MAX_LENGTH)


@dataclass(frozen=True, slots=True)
class ApplicationDraft:
    """Validated input for tracking a job application."""

    job_id: JobId
    status: ApplicationStatus = ApplicationStatus.SAVED
    notes: str | None = None
    applied_at: date | None = None
    follow_up_at: datetime | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.status, ApplicationStatus):
            object.__setattr__(self, "status", ApplicationStatus(self.status))
        object.__setattr__(self, "notes", _validate_notes(self.notes))
        _require_aware_datetime(self.follow_up_at, field="follow_up_at")
        object.__setattr__(self, "tags", clean_tags(self.tags))


@dataclass(frozen=True, slots=True)
class ApplicationPatch:
    """Partial update for an application. ``None`` means "leave unchanged".

    ``follow_up_at=None`` also means unchanged — clearing the follow-up is
    the explicit ``clear_follow_up`` flag (set by the route when the client
    sends ``followUpAt: null``).
    """

    status: ApplicationStatus | None = None
    notes: str | None = None
    applied_at: date | None = None
    follow_up_at: datetime | None = None
    clear_follow_up: bool = False
    tags: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", _coerce_status(self.status))
        if self.notes is not None:
            object.__setattr__(self, "notes", _validate_notes(self.notes))
        if self.clear_follow_up and self.follow_up_at is not None:
            raise DomainValidationError("clear_follow_up cannot be combined with follow_up_at")
        _require_aware_datetime(self.follow_up_at, field="follow_up_at")
        if self.tags is not None:
            object.__setattr__(self, "tags", clean_tags(self.tags))


@dataclass(frozen=True, slots=True)
class Application:
    """Persisted job application entity."""

    id: ApplicationId
    job_id: JobId
    portfolio_id: PortfolioId
    status: ApplicationStatus
    notes: str | None
    applied_at: date | None
    status_changed_at: datetime
    created_at: datetime
    updated_at: datetime
    follow_up_at: datetime | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_aware_datetime(self.status_changed_at, field="status_changed_at")
        _require_aware_datetime(self.created_at, field="created_at")
        _require_aware_datetime(self.updated_at, field="updated_at")
        _require_aware_datetime(self.follow_up_at, field="follow_up_at")
        object.__setattr__(self, "tags", clean_tags(self.tags))


@dataclass(frozen=True, slots=True)
class ApplicationFilter:
    """Query filters for listing applications."""

    status: ApplicationStatus | None = None
    job_id: JobId | None = None
    tag: str | None = None
    follow_up: ApplicationFollowUpFilter | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", _coerce_status(self.status))
        object.__setattr__(self, "follow_up", _coerce_follow_up(self.follow_up))
        if self.tag is not None:
            cleaned_tag = clean_tags((self.tag,))
            object.__setattr__(self, "tag", cleaned_tag[0] if cleaned_tag else None)


class ApplicationRepository(Protocol):
    """Persistence contract used by the application service."""

    def list_by(
        self,
        *,
        filters: ApplicationFilter,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        """Return applications matching filters, newest first."""
        ...

    def get(self, application_id: ApplicationId) -> Application | None:
        """Return a single application by id, or None."""
        ...

    def get_by_job(self, job_id: JobId) -> Application | None:
        """Return the application tracking a job, or None."""
        ...

    def list_by_job_ids(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Application]:
        """Return applications keyed by job id (batch lookup)."""
        ...

    def list_by_ids(self, ids: tuple[ApplicationId, ...]) -> list[Application]:
        """Return applications for the given ids (batch lookup)."""
        ...

    def list_follow_ups(self, start: datetime, end: datetime) -> list[Application]:
        """Return applications with ``follow_up_at`` in ``[start, end)``, soonest first."""
        ...

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        """Persist a validated draft and return the stored application."""
        ...

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        """Apply a partial update and return the updated application, or None."""
        ...
