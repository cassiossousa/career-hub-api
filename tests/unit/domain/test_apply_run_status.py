"""State-machine surface tests for ``apply_run_status``.

Transition edges live in ``test_apply_runs.py``; this file pins the
status-set helpers the service layer relies on.
"""

import pytest

from job_tracker_api.domain.apply_run_status import (
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
    can_transition,
    is_active_status,
    require_transition,
)


class TestActiveStatuses:
    @pytest.mark.parametrize(
        "status",
        [
            ApplyRunStatus.QUEUED,
            ApplyRunStatus.INSPECTING,
            ApplyRunStatus.READY_FOR_REVIEW,
            ApplyRunStatus.APPROVED,
            ApplyRunStatus.AWAITING_FILL,
            ApplyRunStatus.FILLING,
            ApplyRunStatus.FILLED,
            ApplyRunStatus.NEEDS_HUMAN,
        ],
    )
    def test_in_flight_statuses_are_active(self, status: ApplyRunStatus) -> None:
        assert is_active_status(status)

    @pytest.mark.parametrize(
        "status",
        [ApplyRunStatus.SUBMITTED, ApplyRunStatus.SKIPPED, ApplyRunStatus.FAILED],
    )
    def test_terminal_or_retryable_statuses_are_not_active(self, status: ApplyRunStatus) -> None:
        # FAILED is retryable via QUEUED but does not block a fresh enqueue.
        assert not is_active_status(status)


class TestDirectFillClaim:
    """Any fillable status may be claimed straight into ``filling``."""

    @pytest.mark.parametrize(
        "status",
        [
            ApplyRunStatus.QUEUED,
            ApplyRunStatus.READY_FOR_REVIEW,
            ApplyRunStatus.NEEDS_HUMAN,
            ApplyRunStatus.AWAITING_FILL,
        ],
    )
    def test_fillable_statuses_claim_directly(self, status: ApplyRunStatus) -> None:
        assert can_transition(status, ApplyRunStatus.FILLING)
        require_transition(status, ApplyRunStatus.FILLING)

    @pytest.mark.parametrize(
        "status",
        [
            ApplyRunStatus.INSPECTING,
            ApplyRunStatus.APPROVED,
            ApplyRunStatus.FILLED,
            ApplyRunStatus.FAILED,
            ApplyRunStatus.SUBMITTED,
            ApplyRunStatus.SKIPPED,
        ],
    )
    def test_non_fillable_statuses_cannot_claim(self, status: ApplyRunStatus) -> None:
        assert not can_transition(status, ApplyRunStatus.FILLING)
        with pytest.raises(InvalidApplyRunTransitionError):
            require_transition(status, ApplyRunStatus.FILLING)
