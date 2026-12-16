"""ApplyFillService: FILL_WITH_EXTENSION review-action transitions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.validation import DomainValidationError

from .apply_harness import make_inspection

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


class TestFillWithExtensionAction:
    def _ready_run(self, harness: ApplyHarness) -> ApplyRun:
        harness.seed_facts()
        harness.ats.inspection = make_inspection()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        return harness.runs.runs[-1]

    def test_ready_for_review_transitions_to_awaiting_fill(self, harness: ApplyHarness) -> None:
        run = self._ready_run(harness)
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        updated = harness.service.review(
            run.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
        )
        assert updated.status is ApplyRunStatus.AWAITING_FILL

    def test_unanswered_required_blocks_fill_request(self, harness: ApplyHarness) -> None:
        """`inspected()` leaves required fields unanswered without facts."""
        run = harness.inspected()
        with pytest.raises(DomainValidationError, match="required fields unanswered"):
            harness.service.review(
                run.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
            )

    def test_approved_run_cannot_request_fill(self, harness: ApplyHarness) -> None:
        approved, _app_id = harness.approved()
        assert approved.status is ApplyRunStatus.APPROVED
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.review(
                approved.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
            )
