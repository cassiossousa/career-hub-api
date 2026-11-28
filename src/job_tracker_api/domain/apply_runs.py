"""Apply-run domain: queue entity, state machine, and repository protocol.

An ``ApplyRun`` tracks one automated application attempt against a job's
employer ATS. The worker claims ``queued`` runs, inspects the form, and
parks them at ``ready_for_review``; a human approves via the API, and the
run waits at ``approved`` until the human submits the application
themselves on the employer site and records it via ``mark_submitted``.
Submission is review-gated AND manual — no code path ever posts to an
ATS. Form/answer types and the ``AtsGateway`` protocol live in
``domain/apply_forms.py``. See ``.agents/context/0029-apply-runs.md``,
``.agents/context/0030-ats-adapters.md``, and ``.agents/context/0032-manual-submit.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.apply_forms import (
    APPLY_MAX_ANSWERS,
    APPLY_MAX_FIELDS,
    ApplyFormField,
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.validation import (
    BIGINT_MAX,
    ApplicationId,
    ApplyRunId,
    DomainValidationError,
    JobId,
    clean_optional_text,
    clean_text,
)

APPLY_RUN_ERROR_MAX_LENGTH = 500


class ApplyRunNotFoundError(LookupError):
    """Raised when a referenced apply run does not exist."""


class ApplyRunConflictError(ValueError):
    """Raised when enqueueing would violate the one-active-run rule."""


class InvalidApplyRunTransitionError(ValueError):
    """Raised when a status transition is not allowed by the state machine."""


class AtsUnsupportedError(LookupError):
    """Raised by adapters for providers/forms that cannot be automated."""


class AtsFetchError(RuntimeError):
    """Raised by adapters when the ATS endpoint cannot be reached."""


class ApplyReviewAction(StrEnum):
    """Human decisions on a run in ``ready_for_review``/``needs_human``."""

    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    RETRY = "retry"
    MARK_SUBMITTED = "mark_submitted"


class ApplyRunStatus(StrEnum):
    """Lifecycle of one apply run; terminal states have no outgoing edges."""

    QUEUED = "queued"
    INSPECTING = "inspecting"
    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    SUBMITTED = "submitted"
    FAILED = "failed"
    SKIPPED = "skipped"
    NEEDS_HUMAN = "needs_human"


_ACTIVE_STATUSES = frozenset(
    {
        ApplyRunStatus.QUEUED,
        ApplyRunStatus.INSPECTING,
        ApplyRunStatus.READY_FOR_REVIEW,
        ApplyRunStatus.APPROVED,
        ApplyRunStatus.NEEDS_HUMAN,
    }
)

_TRANSITIONS: dict[ApplyRunStatus, frozenset[ApplyRunStatus]] = {
    ApplyRunStatus.QUEUED: frozenset({ApplyRunStatus.INSPECTING}),
    ApplyRunStatus.INSPECTING: frozenset(
        {
            ApplyRunStatus.READY_FOR_REVIEW,
            ApplyRunStatus.NEEDS_HUMAN,
            ApplyRunStatus.FAILED,
            # Rate-limit deferral: a claimed run goes back to queued when
            # the daily inspection budget is exhausted (ADR 0034).
            ApplyRunStatus.QUEUED,
        }
    ),
    ApplyRunStatus.READY_FOR_REVIEW: frozenset(
        {
            ApplyRunStatus.APPROVED,
            ApplyRunStatus.SKIPPED,
            ApplyRunStatus.NEEDS_HUMAN,
        }
    ),
    ApplyRunStatus.APPROVED: frozenset({ApplyRunStatus.SUBMITTED, ApplyRunStatus.SKIPPED}),
    ApplyRunStatus.NEEDS_HUMAN: frozenset(
        {ApplyRunStatus.QUEUED, ApplyRunStatus.READY_FOR_REVIEW, ApplyRunStatus.SKIPPED}
    ),
    ApplyRunStatus.FAILED: frozenset({ApplyRunStatus.QUEUED}),
    ApplyRunStatus.SUBMITTED: frozenset(),
    ApplyRunStatus.SKIPPED: frozenset(),
}


def can_transition(current: ApplyRunStatus, target: ApplyRunStatus) -> bool:
    """Return True when ``current -> target`` is a legal state-machine edge."""
    return target in _TRANSITIONS[current]


def require_transition(current: ApplyRunStatus, target: ApplyRunStatus) -> None:
    """Raise ``InvalidApplyRunTransitionError`` on illegal transitions."""
    if not can_transition(current, target):
        raise InvalidApplyRunTransitionError(
            f"apply run cannot transition {current.value} -> {target.value}"
        )


def is_active_status(status: ApplyRunStatus) -> bool:
    """True for statuses that block enqueueing a new run for the application."""
    return status in _ACTIVE_STATUSES


@dataclass(frozen=True, slots=True)
class ApplyRunDraft:
    """Validated input for enqueueing an apply run."""

    application_id: ApplicationId
    job_id: JobId
    provider: ApplyProvider = ApplyProvider.UNKNOWN

    def __post_init__(self) -> None:
        if not isinstance(self.provider, ApplyProvider):
            object.__setattr__(self, "provider", ApplyProvider(self.provider))
        for value, name in ((self.application_id, "application_id"), (self.job_id, "job_id")):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise DomainValidationError(f"{name} must be a positive integer")
            if value > BIGINT_MAX:
                raise DomainValidationError(f"{name} exceeds BIGINT range")


@dataclass(frozen=True, slots=True)
class ApplyRun:
    """Persisted apply-run entity."""

    id: ApplyRunId
    application_id: ApplicationId
    job_id: JobId
    status: ApplyRunStatus
    provider: ApplyProvider
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None = None
    attempt: int = 0
    form_fields: tuple[ApplyFormField, ...] = ()
    proposed_answers: Mapping[str, ProposedAnswer] = field(default_factory=dict)
    result: Mapping[str, object] | None = None
    artifacts: Mapping[str, object] = field(default_factory=dict)
    error: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ApplyRunStatus):
            object.__setattr__(self, "status", ApplyRunStatus(self.status))
        if not isinstance(self.provider, ApplyProvider):
            object.__setattr__(self, "provider", ApplyProvider(self.provider))
        if self.attempt < 0:
            raise DomainValidationError("attempt must be non-negative")
        if len(self.form_fields) > APPLY_MAX_FIELDS:
            raise DomainValidationError(f"form_fields must have at most {APPLY_MAX_FIELDS} entries")
        if len(self.proposed_answers) > APPLY_MAX_ANSWERS:
            raise DomainValidationError(
                f"proposed_answers must have at most {APPLY_MAX_ANSWERS} entries"
            )
        object.__setattr__(
            self,
            "error",
            clean_optional_text(self.error, field="error", max_length=APPLY_RUN_ERROR_MAX_LENGTH),
        )
        for value, name in (
            (self.created_at, "created_at"),
            (self.updated_at, "updated_at"),
        ):
            if value.tzinfo is None:
                raise DomainValidationError(f"{name} must be timezone-aware")
        if self.submitted_at is not None and self.submitted_at.tzinfo is None:
            raise DomainValidationError("submitted_at must be timezone-aware")


@dataclass(frozen=True, slots=True)
class ApplyRunFilter:
    """Query filters for listing apply runs."""

    status: ApplyRunStatus | None = None
    application_id: ApplicationId | None = None

    def __post_init__(self) -> None:
        if self.status is not None and not isinstance(self.status, ApplyRunStatus):
            object.__setattr__(self, "status", ApplyRunStatus(self.status))


@dataclass(frozen=True, slots=True)
class ApplyRunPatch:
    """Review/worker update: ``None`` leaves a field unchanged."""

    status: ApplyRunStatus | None = None
    form_fields: tuple[ApplyFormField, ...] | None = None
    proposed_answers: Mapping[str, ProposedAnswer] | None = None
    result: Mapping[str, object] | None = None
    artifacts: Mapping[str, object] | None = None
    error: str | None = None
    clear_error: bool = False
    submitted: bool = False

    def __post_init__(self) -> None:
        if self.status is not None and not isinstance(self.status, ApplyRunStatus):
            object.__setattr__(self, "status", ApplyRunStatus(self.status))
        if self.form_fields is not None and len(self.form_fields) > APPLY_MAX_FIELDS:
            raise DomainValidationError(f"form_fields must have at most {APPLY_MAX_FIELDS} entries")
        if self.proposed_answers is not None and len(self.proposed_answers) > APPLY_MAX_ANSWERS:
            raise DomainValidationError(
                f"proposed_answers must have at most {APPLY_MAX_ANSWERS} entries"
            )
        if self.clear_error and self.error is not None:
            raise DomainValidationError("clear_error cannot be combined with error")
        if self.error is not None:
            object.__setattr__(
                self,
                "error",
                clean_text(self.error, field="error", max_length=APPLY_RUN_ERROR_MAX_LENGTH),
            )


class ApplyRunRepository(Protocol):
    """Persistence contract used by the apply-run service."""

    def add(self, draft: ApplyRunDraft) -> ApplyRun:
        """Persist a queued run and return the stored entity."""
        ...

    def get(self, run_id: ApplyRunId) -> ApplyRun | None:
        """Return a single run by id, or None."""
        ...

    def get_active_for_application(self, application_id: ApplicationId) -> ApplyRun | None:
        """Return the application's non-terminal run, or None."""
        ...

    def list_by(
        self,
        *,
        status: ApplyRunStatus | None,
        application_id: ApplicationId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplyRun], int]:
        """Return runs newest first with the total count."""
        ...

    def claim_queued(self) -> ApplyRun | None:
        """Atomically claim the oldest queued run as ``inspecting``."""
        ...

    def update(self, run_id: ApplyRunId, patch: ApplyRunPatch) -> ApplyRun | None:
        """Apply a partial update and return the updated run, or None."""
        ...
