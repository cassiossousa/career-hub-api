"""Apply-run state machine: statuses, review actions, transition rules.

Split from ``apply_runs`` to keep modules under the length cap; the run
entity, draft/filter/patch types, and repository protocol stay there. See
``.agents/context/0029-apply-runs.md`` and ``.agents/context/0032-manual-submit.md``.
"""

from __future__ import annotations

from enum import StrEnum


class InvalidApplyRunTransitionError(ValueError):
    """Raised when a status transition is not allowed by the state machine."""


class ApplyReviewAction(StrEnum):
    """Human decisions on a run in ``ready_for_review``/``needs_human``."""

    APPROVE = "approve"
    REJECT = "reject"
    EDIT = "edit"
    RETRY = "retry"
    MARK_SUBMITTED = "mark_submitted"
    FILL_WITH_EXTENSION = "fill_with_extension"


class ApplyRunStatus(StrEnum):
    """Lifecycle of one apply run; terminal states have no outgoing edges."""

    QUEUED = "queued"
    INSPECTING = "inspecting"
    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    # Browser-extension fill path: the human approves filling (not
    # submission) and the extension drives the employer's form up to —
    # never including — the submit button (ADR 0039).
    AWAITING_FILL = "awaiting_fill"
    FILLING = "filling"
    FILLED = "filled"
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
        ApplyRunStatus.AWAITING_FILL,
        ApplyRunStatus.FILLING,
        ApplyRunStatus.FILLED,
        ApplyRunStatus.NEEDS_HUMAN,
    }
)

_TRANSITIONS: dict[ApplyRunStatus, frozenset[ApplyRunStatus]] = {
    ApplyRunStatus.QUEUED: frozenset(
        {
            ApplyRunStatus.INSPECTING,
            # The extension may claim a fill without waiting for the
            # inspection/review pipeline - the human reviews the filled
            # form in the browser before submitting (ADR 0039).
            ApplyRunStatus.FILLING,
        }
    ),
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
            ApplyRunStatus.AWAITING_FILL,
            ApplyRunStatus.FILLING,
            ApplyRunStatus.SKIPPED,
            ApplyRunStatus.NEEDS_HUMAN,
        }
    ),
    ApplyRunStatus.APPROVED: frozenset({ApplyRunStatus.SUBMITTED, ApplyRunStatus.SKIPPED}),
    ApplyRunStatus.AWAITING_FILL: frozenset(
        {
            ApplyRunStatus.FILLING,
            ApplyRunStatus.NEEDS_HUMAN,
            ApplyRunStatus.QUEUED,
            ApplyRunStatus.SKIPPED,
        }
    ),
    ApplyRunStatus.FILLING: frozenset(
        {
            ApplyRunStatus.FILLED,
            ApplyRunStatus.NEEDS_HUMAN,
            ApplyRunStatus.FAILED,
        }
    ),
    ApplyRunStatus.FILLED: frozenset(
        {ApplyRunStatus.SUBMITTED, ApplyRunStatus.NEEDS_HUMAN, ApplyRunStatus.SKIPPED}
    ),
    ApplyRunStatus.NEEDS_HUMAN: frozenset(
        {
            ApplyRunStatus.QUEUED,
            ApplyRunStatus.READY_FOR_REVIEW,
            ApplyRunStatus.AWAITING_FILL,
            ApplyRunStatus.FILLING,
            ApplyRunStatus.SKIPPED,
        }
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
