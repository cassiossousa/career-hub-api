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


def _require_aware_datetime(value: datetime | None, *, field: str) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise DomainValidationError(f"{field} must be timezone-aware")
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

    def __post_init__(self) -> None:
        if not isinstance(self.status, ApplicationStatus):
            object.__setattr__(self, "status", ApplicationStatus(self.status))
        object.__setattr__(self, "notes", _validate_notes(self.notes))


@dataclass(frozen=True, slots=True)
class ApplicationPatch:
    """Partial update for an application. ``None`` means "leave unchanged"."""

    status: ApplicationStatus | None = None
    notes: str | None = None
    applied_at: date | None = None

    def __post_init__(self) -> None:
        if self.status is not None and not isinstance(self.status, ApplicationStatus):
            object.__setattr__(self, "status", ApplicationStatus(self.status))
        if self.notes is not None:
            object.__setattr__(self, "notes", _validate_notes(self.notes))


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

    def __post_init__(self) -> None:
        _require_aware_datetime(self.status_changed_at, field="status_changed_at")
        _require_aware_datetime(self.created_at, field="created_at")


@dataclass(frozen=True, slots=True)
class ApplicationFilter:
    """Query filters for listing applications."""

    status: ApplicationStatus | None = None
    job_id: JobId | None = None

    def __post_init__(self) -> None:
        if self.status is not None and not isinstance(self.status, ApplicationStatus):
            object.__setattr__(self, "status", ApplicationStatus(self.status))


class ApplicationRepository(Protocol):
    """Persistence contract used by the application service."""

    def list_by(
        self,
        *,
        status: ApplicationStatus | None,
        job_id: JobId | None,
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

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        """Persist a validated draft and return the stored application."""
        ...

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        """Apply a partial update and return the updated application, or None."""
        ...
