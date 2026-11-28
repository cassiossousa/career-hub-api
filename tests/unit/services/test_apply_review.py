"""ApplyRunReviewer guards: review decisions vs application state."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from job_tracker_api.domain.applications import ApplicationPatch, ApplicationStatus
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRunConflictError,
    ApplyRunStatus,
)
from job_tracker_api.domain.validation import DomainValidationError

if TYPE_CHECKING:
    from tests.unit.services.conftest import ApplyHarness


class TestApproveGuard:
    """Approval is the dedup gate: an application that already left
    ``saved`` (e.g. the human submitted manually) must not park a run."""

    def test_approve_blocked_when_application_already_applied(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        harness.apps.update(run.application_id, ApplicationPatch(status=ApplicationStatus.APPLIED))
        with pytest.raises(ApplyRunConflictError):
            harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)

    def test_approve_blocked_when_application_rejected(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        harness.apps.update(run.application_id, ApplicationPatch(status=ApplicationStatus.REJECTED))
        with pytest.raises(ApplyRunConflictError):
            harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)

    def test_saved_application_still_approves(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        edited = harness.service.review(
            run.id,
            action=ApplyReviewAction.EDIT,
            answers={"email": "me@x.com", "auth": "Yes"},
        )
        approved = harness.service.review(edited.id, action=ApplyReviewAction.APPROVE, answers=None)
        assert approved.status is ApplyRunStatus.APPROVED

    def test_missing_required_still_raises_validation(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        with pytest.raises(DomainValidationError):
            harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)
