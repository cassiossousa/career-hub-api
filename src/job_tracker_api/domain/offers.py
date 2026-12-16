"""Offer domain types: compensation records per application.

An application may have several offers (re-negotiation, competing offers);
at most one may be ``accepted`` at a time — enforced by the service with a
409 on a second accept. See ``.agents/context/0019-offers.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.job_types import _require_aware_datetime, _validate_salary
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    DuplicateJobError,
    OfferId,
    clean_optional_text,
)

OFFER_NOTES_MAX_LENGTH = 4000
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


class OfferStatus(StrEnum):
    RECEIVED = "received"
    NEGOTIATING = "negotiating"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


class OfferNotFoundError(LookupError):
    """Raised when a referenced offer does not exist."""


class OfferConflictError(DuplicateJobError):
    """Raised when a second offer for the same application is accepted."""


def _clean_currency(value: str) -> str:
    cleaned = value.strip().upper()
    if not CURRENCY_PATTERN.match(cleaned):
        raise DomainValidationError("currency must be a 3-letter ISO code")
    return cleaned


def _clean_notes(value: str | None, *, field: str) -> str | None:
    return clean_optional_text(value, field=field, max_length=OFFER_NOTES_MAX_LENGTH)


def _validate_decided_at(value: datetime | None) -> datetime | None:
    return _require_aware_datetime(value, field="decided_at")


@dataclass(frozen=True, slots=True)
class OfferDraft:
    """Validated input for recording an offer."""

    application_id: ApplicationId
    currency: str
    salary_min: int | None = None
    salary_max: int | None = None
    equity_notes: str | None = None
    benefits_notes: str | None = None
    status: OfferStatus = OfferStatus.RECEIVED
    decided_at: datetime | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "currency", _clean_currency(self.currency))
        _validate_salary(self.salary_min, self.salary_max)
        object.__setattr__(
            self, "equity_notes", _clean_notes(self.equity_notes, field="equity_notes")
        )
        object.__setattr__(
            self, "benefits_notes", _clean_notes(self.benefits_notes, field="benefits_notes")
        )
        if not isinstance(self.status, OfferStatus):
            object.__setattr__(self, "status", OfferStatus(self.status))
        object.__setattr__(self, "decided_at", _validate_decided_at(self.decided_at))
        object.__setattr__(self, "notes", _clean_notes(self.notes, field="notes"))


@dataclass(frozen=True, slots=True)
class OfferPatch:
    """Partial update; ``None`` means unchanged, ``clear_*`` clears nullables."""

    currency: str | None = None
    salary_min: int | None = None
    clear_salary_min: bool = False
    salary_max: int | None = None
    clear_salary_max: bool = False
    equity_notes: str | None = None
    clear_equity_notes: bool = False
    benefits_notes: str | None = None
    clear_benefits_notes: bool = False
    status: OfferStatus | None = None
    decided_at: datetime | None = None
    clear_decided_at: bool = False
    notes: str | None = None
    clear_notes: bool = False

    def __post_init__(self) -> None:
        _check_offer_clears(self)
        if self.currency is not None:
            object.__setattr__(self, "currency", _clean_currency(self.currency))
        object.__setattr__(self, "decided_at", _validate_decided_at(self.decided_at))
        _clean_offer_notes(self)
        object.__setattr__(self, "status", _coerce_offer_status(self.status))


def _clean_offer_notes(patch: OfferPatch) -> None:
    if patch.equity_notes is not None:
        object.__setattr__(
            patch, "equity_notes", _clean_notes(patch.equity_notes, field="equity_notes")
        )
    if patch.benefits_notes is not None:
        object.__setattr__(
            patch,
            "benefits_notes",
            _clean_notes(patch.benefits_notes, field="benefits_notes"),
        )
    if patch.notes is not None:
        object.__setattr__(patch, "notes", _clean_notes(patch.notes, field="notes"))


def _coerce_offer_status(value: OfferStatus | None) -> OfferStatus | None:
    if value is None or isinstance(value, OfferStatus):
        return value
    return OfferStatus(value)


def _check_offer_clears(patch: OfferPatch) -> None:
    for flag, value, field in (
        (patch.clear_salary_min, patch.salary_min, "salary_min"),
        (patch.clear_salary_max, patch.salary_max, "salary_max"),
        (patch.clear_equity_notes, patch.equity_notes, "equity_notes"),
        (patch.clear_benefits_notes, patch.benefits_notes, "benefits_notes"),
        (patch.clear_decided_at, patch.decided_at, "decided_at"),
        (patch.clear_notes, patch.notes, "notes"),
    ):
        if flag and value is not None:
            raise DomainValidationError(f"clear flag cannot be combined with {field}")


@dataclass(frozen=True, slots=True)
class Offer:
    """Persisted offer."""

    id: OfferId
    application_id: ApplicationId
    currency: str
    salary_min: int | None
    salary_max: int | None
    equity_notes: str | None
    benefits_notes: str | None
    status: OfferStatus
    decided_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class OfferRepository(Protocol):
    """Persistence contract for offers."""

    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        """Return offers for one application, newest first."""
        ...

    def list_all(
        self, *, status: OfferStatus | None, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        """Return offers across applications, optionally filtered by status."""
        ...

    def get(self, offer_id: OfferId) -> Offer | None:
        """Return a single offer by id, or None."""
        ...

    def has_accepted(
        self, application_id: ApplicationId, *, exclude: OfferId | None = None
    ) -> bool:
        """Return True when another offer of the application is accepted."""
        ...

    def add(self, draft: OfferDraft) -> Offer:
        """Persist a validated draft and return the stored offer."""
        ...

    def update(self, offer_id: OfferId, patch: OfferPatch) -> Offer | None:
        """Apply a partial update; returns merged entity or None."""
        ...

    def delete(self, offer_id: OfferId) -> bool:
        """Delete an offer; return False when it does not exist."""
        ...
