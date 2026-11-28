"""Interview scheduling domain types and repository protocol.

Interviews hang off an application (one application → many rounds).
``outcome`` stays ``pending`` until the user records what happened;
nullable text fields clear via explicit ``clear_*`` flags on the patch,
mirroring ``ApplicationPatch.clear_follow_up``. See
``.agents/context/0017-interviews-calendar.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    InterviewId,
    clean_optional_text,
)

INTERVIEW_NOTES_MAX_LENGTH = 2000
INTERVIEW_LABEL_MAX_LENGTH = 120
INTERVIEW_LOCATION_MAX_LENGTH = 500
INTERVIEW_DURATION_MIN_MINUTES = 1
INTERVIEW_DURATION_MAX_MINUTES = 480


class InterviewMode(StrEnum):
    """How the interview is conducted."""

    ONSITE = "onsite"
    REMOTE = "remote"
    VIDEO = "video"
    PHONE = "phone"


class InterviewOutcome(StrEnum):
    """Recorded result of an interview round."""

    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class InterviewNotFoundError(LookupError):
    """Raised when a referenced interview does not exist."""


def _require_aware(value: datetime | None, *, field: str) -> datetime | None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise DomainValidationError(f"{field} must be timezone-aware")
    return value


def _validate_duration(value: int | None) -> int | None:
    if value is None:
        return None
    if not INTERVIEW_DURATION_MIN_MINUTES <= value <= INTERVIEW_DURATION_MAX_MINUTES:
        raise DomainValidationError(
            f"duration_minutes must be between {INTERVIEW_DURATION_MIN_MINUTES} "
            f"and {INTERVIEW_DURATION_MAX_MINUTES}"
        )
    return value


@dataclass(frozen=True, slots=True)
class InterviewDraft:
    """Validated input for scheduling an interview round."""

    application_id: ApplicationId
    scheduled_at: datetime
    duration_minutes: int | None = None
    mode: InterviewMode = InterviewMode.VIDEO
    round_label: str | None = None
    location: str | None = None
    notes: str | None = None
    outcome: InterviewOutcome = InterviewOutcome.PENDING

    def __post_init__(self) -> None:
        _require_aware(self.scheduled_at, field="scheduled_at")
        object.__setattr__(self, "duration_minutes", _validate_duration(self.duration_minutes))
        if not isinstance(self.mode, InterviewMode):
            object.__setattr__(self, "mode", InterviewMode(self.mode))
        if not isinstance(self.outcome, InterviewOutcome):
            object.__setattr__(self, "outcome", InterviewOutcome(self.outcome))
        object.__setattr__(
            self,
            "round_label",
            clean_optional_text(
                self.round_label, field="round_label", max_length=INTERVIEW_LABEL_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "location",
            clean_optional_text(
                self.location, field="location", max_length=INTERVIEW_LOCATION_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "notes",
            clean_optional_text(self.notes, field="notes", max_length=INTERVIEW_NOTES_MAX_LENGTH),
        )


@dataclass(frozen=True, slots=True)
class InterviewPatch:
    """Partial update for an interview.

    ``None`` means "leave unchanged" for every field. Nullable columns
    clear through the matching ``clear_*`` flag — set by the route when
    the client sends an explicit JSON ``null``.
    """

    scheduled_at: datetime | None = None
    duration_minutes: int | None = None
    clear_duration: bool = False
    mode: InterviewMode | None = None
    outcome: InterviewOutcome | None = None
    round_label: str | None = None
    clear_round_label: bool = False
    location: str | None = None
    clear_location: bool = False
    notes: str | None = None
    clear_notes: bool = False

    def __post_init__(self) -> None:
        _validate_patch_invariants(self)
        if self.scheduled_at is not None:
            _require_aware(self.scheduled_at, field="scheduled_at")
        if self.duration_minutes is not None:
            object.__setattr__(self, "duration_minutes", _validate_duration(self.duration_minutes))
        if self.mode is not None and not isinstance(self.mode, InterviewMode):
            object.__setattr__(self, "mode", InterviewMode(self.mode))
        if self.outcome is not None and not isinstance(self.outcome, InterviewOutcome):
            object.__setattr__(self, "outcome", InterviewOutcome(self.outcome))
        if self.round_label is not None:
            object.__setattr__(
                self,
                "round_label",
                clean_optional_text(
                    self.round_label, field="round_label", max_length=INTERVIEW_LABEL_MAX_LENGTH
                ),
            )
        if self.location is not None:
            object.__setattr__(
                self,
                "location",
                clean_optional_text(
                    self.location, field="location", max_length=INTERVIEW_LOCATION_MAX_LENGTH
                ),
            )
        if self.notes is not None:
            object.__setattr__(
                self,
                "notes",
                clean_optional_text(
                    self.notes, field="notes", max_length=INTERVIEW_NOTES_MAX_LENGTH
                ),
            )


def _validate_patch_invariants(patch: InterviewPatch) -> None:
    """Reject clear flags combined with an explicit value (forward ref safe)."""
    if patch.clear_duration and patch.duration_minutes is not None:
        raise DomainValidationError("clear_duration cannot be combined with duration_minutes")
    if patch.clear_round_label and patch.round_label is not None:
        raise DomainValidationError("clear_round_label cannot be combined with round_label")
    if patch.clear_location and patch.location is not None:
        raise DomainValidationError("clear_location cannot be combined with location")
    if patch.clear_notes and patch.notes is not None:
        raise DomainValidationError("clear_notes cannot be combined with notes")


@dataclass(frozen=True, slots=True)
class Interview:
    """Persisted interview round."""

    id: InterviewId
    application_id: ApplicationId
    scheduled_at: datetime
    duration_minutes: int | None
    mode: InterviewMode
    outcome: InterviewOutcome
    round_label: str | None
    location: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        _require_aware(self.scheduled_at, field="scheduled_at")
        _require_aware(self.created_at, field="created_at")
        _require_aware(self.updated_at, field="updated_at")
        if not isinstance(self.mode, InterviewMode):
            object.__setattr__(self, "mode", InterviewMode(self.mode))
        if not isinstance(self.outcome, InterviewOutcome):
            object.__setattr__(self, "outcome", InterviewOutcome(self.outcome))


class InterviewRepository(Protocol):
    """Persistence contract used by the interview service."""

    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Interview], int]:
        """Return interviews for an application, soonest first."""
        ...

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interview]:
        """Return interviews with ``scheduled_at`` in ``[start, end)``, soonest first."""
        ...

    def get(self, interview_id: InterviewId) -> Interview | None:
        """Return a single interview by id, or None."""
        ...

    def add(self, draft: InterviewDraft) -> Interview:
        """Persist a validated draft and return the stored interview."""
        ...

    def update(self, interview_id: InterviewId, patch: InterviewPatch) -> Interview | None:
        """Apply a partial update and return the updated interview, or None."""
        ...

    def delete(self, interview_id: InterviewId) -> bool:
        """Delete an interview; return False when it does not exist."""
        ...
