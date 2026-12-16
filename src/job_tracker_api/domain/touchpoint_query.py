"""Bounded list query and persistence contract for touchpoints."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from job_tracker_api.domain.touchpoint_patch import TouchpointPatch
from job_tracker_api.domain.touchpoints import (
    TOUCHPOINT_Q_MAX_LENGTH,
    Touchpoint,
    TouchpointChannel,
    TouchpointDraft,
    TouchpointKind,
    TouchpointOutcome,
    TouchpointSort,
    _coerce_opt_enum,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    TouchpointId,
    clean_text,
)


@dataclass(frozen=True, slots=True)
class TouchpointQuery:
    """Bounded list query for touchpoints."""

    kind: TouchpointKind | None = None
    channel: TouchpointChannel | None = None
    outcome: TouchpointOutcome | None = None
    contact_id: ContactId | None = None
    application_id: ApplicationId | None = None
    occurred_from: date | None = None
    occurred_to: date | None = None
    q: str | None = None
    sort: TouchpointSort = TouchpointSort.OCCURRED_DESC
    limit: int = 50
    offset: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _coerce_opt_enum(self.kind, TouchpointKind))
        object.__setattr__(self, "channel", _coerce_opt_enum(self.channel, TouchpointChannel))
        object.__setattr__(self, "outcome", _coerce_opt_enum(self.outcome, TouchpointOutcome))
        object.__setattr__(
            self,
            "sort",
            _coerce_opt_enum(self.sort, TouchpointSort) or TouchpointSort.OCCURRED_DESC,
        )
        if self.q is not None:
            cleaned = clean_text(self.q, field="q", max_length=TOUCHPOINT_Q_MAX_LENGTH)
            object.__setattr__(self, "q", cleaned)
        if (
            self.occurred_from is not None
            and self.occurred_to is not None
            and self.occurred_from > self.occurred_to
        ):
            raise DomainValidationError("occurred_from must not be after occurred_to")


class TouchpointRepository(Protocol):
    """Persistence contract used by the touchpoint service."""

    def list_filtered(self, query: TouchpointQuery) -> tuple[list[Touchpoint], int]:
        """Return filtered touchpoints with the total count."""
        raise NotImplementedError

    def get(self, touchpoint_id: TouchpointId) -> Touchpoint | None:
        """Return a single touchpoint by id, or None."""
        raise NotImplementedError

    def add(self, draft: TouchpointDraft) -> Touchpoint:
        """Persist a validated draft and return the stored touchpoint."""
        raise NotImplementedError

    def update(self, touchpoint_id: TouchpointId, patch: TouchpointPatch) -> Touchpoint | None:
        """Apply a partial update and return the updated touchpoint, or None."""
        raise NotImplementedError

    def delete(self, touchpoint_id: TouchpointId) -> bool:
        """Delete an touchpoint; return False when it does not exist."""
        raise NotImplementedError

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Touchpoint]:
        """Return touchpoints overlapping ``[start, end)`` for the calendar feed.

        Timed rows match on ``occurred_at``; date-only rows (``occurred_at``
        NULL) match when ``occurred_on`` falls inside the range's UTC dates.
        """
        raise NotImplementedError
