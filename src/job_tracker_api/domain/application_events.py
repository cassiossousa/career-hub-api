"""Application timeline events: immutable audit log per application.

Every mutation that matters (creation, status transitions, note edits,
follow-up scheduling) appends one event row in the same transaction, so the
timeline is a faithful history rather than a best-effort log. See
``.agents/context/0016-application-depth.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    ApplicationEventId,
    ApplicationId,
    DomainValidationError,
)


class ApplicationEventKind(StrEnum):
    """Kinds of timeline entries emitted by the application service."""

    CREATED = "created"
    STATUS_CHANGED = "status_changed"
    NOTE_ADDED = "note_added"
    FOLLOW_UP_SET = "follow_up_set"
    FOLLOW_UP_CLEARED = "follow_up_cleared"
    APPLY_ENQUEUED = "apply_enqueued"
    APPLY_APPROVED = "apply_approved"
    APPLY_REJECTED = "apply_rejected"
    APPLY_SUBMITTED = "apply_submitted"
    APPLY_FAILED = "apply_failed"
    APPLY_LLM_DRAFT = "apply_llm_draft"
    APPLY_FILL_REQUESTED = "apply_fill_requested"
    APPLY_FILL_STARTED = "apply_fill_started"
    APPLY_FILL_COMPLETED = "apply_fill_completed"
    APPLY_FILL_BLOCKED = "apply_fill_blocked"
    RESUME_TAILORING = "resume_tailoring"


@dataclass(frozen=True, slots=True)
class ApplicationEvent:
    """Persisted timeline entry."""

    id: ApplicationEventId
    application_id: ApplicationId
    kind: ApplicationEventKind
    payload: Mapping[str, object]
    created_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ApplicationEventKind):
            object.__setattr__(self, "kind", ApplicationEventKind(self.kind))
        if self.created_at.tzinfo is None:
            raise DomainValidationError("created_at must be timezone-aware")


@dataclass(frozen=True, slots=True)
class ApplicationEventDraft:
    """Input for appending a timeline entry."""

    application_id: ApplicationId
    kind: ApplicationEventKind
    payload: Mapping[str, object]

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ApplicationEventKind):
            object.__setattr__(self, "kind", ApplicationEventKind(self.kind))


class ApplicationEventRepository(Protocol):
    """Persistence contract for timeline events."""

    def list_by_application(
        self,
        application_id: ApplicationId,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplicationEvent], int]:
        """Return events newest first with the total count."""
        ...

    def add(self, draft: ApplicationEventDraft) -> ApplicationEvent:
        """Append an event and return the stored row."""
        ...

    def llm_tokens_since(self, since: datetime) -> int:
        """Total LLM tokens (prompt + completion) recorded at/after ``since``.

        Sums ``tokens_in`` + ``tokens_out`` over ``apply_llm_draft`` and
        ``resume_tailoring`` events; backs the monthly token budget
        killswitch. ``since`` is UTC.
        """
        ...
