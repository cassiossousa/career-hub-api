"""Apply-run lifecycle tests: mark_submitted and LLM redraft."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.applications import ApplicationStatus
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunPatch,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.validation import ApplyRunId
from tests.support.fakes.llm import FakeLlmGateway

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


class TestMarkSubmitted:
    """``mark_submitted`` records the human's own submission — never an ATS call."""

    def _mark(self, harness: ApplyHarness, run_id: ApplyRunId) -> ApplyRun:
        return harness.service.review(run_id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)

    def test_mark_submitted_stamps_run(self, harness: ApplyHarness) -> None:
        run, _app_id = harness.approved()
        marked = self._mark(harness, run.id)
        assert marked.status is ApplyRunStatus.SUBMITTED
        assert marked.submitted_at is not None
        assert marked.result == {"submittedBy": "manual"}
        assert ApplicationEventKind.APPLY_SUBMITTED in [e.kind for e in harness.events.events]

    def test_mark_submitted_advances_application(self, harness: ApplyHarness) -> None:
        run, app_id = harness.approved()
        self._mark(harness, run.id)
        application = harness.apps.get(app_id)
        assert application is not None
        assert application.status is ApplicationStatus.APPLIED
        assert application.applied_at is not None
        assert ApplicationEventKind.STATUS_CHANGED in [e.kind for e in harness.events.events]

    def test_mark_submitted_preserves_inspect_metadata(self, harness: ApplyHarness) -> None:
        """``result.formSource`` from the generic fallback survives submit."""
        harness.seed_facts()
        run = harness.inspected()
        harness.runs.update(run.id, ApplyRunPatch(result={"formSource": "generic"}))
        approved = harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)
        marked = self._mark(harness, approved.id)
        assert marked.result == {"formSource": "generic", "submittedBy": "manual"}

    def test_mark_submitted_requires_approved(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        with pytest.raises(InvalidApplyRunTransitionError):
            self._mark(harness, run.id)

    def test_mark_submitted_rejects_terminal_run(self, harness: ApplyHarness) -> None:
        run, _app_id = harness.approved()
        self._mark(harness, run.id)
        with pytest.raises(InvalidApplyRunTransitionError):
            self._mark(harness, run.id)

    def test_approved_run_stays_approved_until_marked(self, harness: ApplyHarness) -> None:
        """Failsafe: approving alone never submits — the run parks."""
        run, app_id = harness.approved()
        assert run.status is ApplyRunStatus.APPROVED
        assert harness.processor.inspect_next() is None
        stored = harness.runs.get(run.id)
        assert stored is not None
        assert stored.status is ApplyRunStatus.APPROVED
        application = harness.apps.get(app_id)
        assert application is not None
        assert application.status is ApplicationStatus.SAVED


class TestRedraft:
    def _ai_run(self, harness: ApplyHarness) -> ApplyRunId:
        run = harness.inspected()
        answers = {
            "essay": ProposedAnswer("Stale", ApplyAnswerSource.AI, 0.6),
            "email": ProposedAnswer("me@x.com", ApplyAnswerSource.MANUAL, 1.0),
        }
        harness.runs.update(run.id, ApplyRunPatch(proposed_answers=answers))
        return run.id

    def _drafter(self, harness: ApplyHarness, payload: str) -> FakeLlmGateway:
        llm = FakeLlmGateway(payload)
        harness.attach_redraft_drafter(llm)
        return llm

    def test_redraft_replaces_ai_answers(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        self._drafter(harness, json.dumps({"answers": {"essay": "Fresh draft"}}))
        updated = harness.service.redraft(run_id)
        assert updated.proposed_answers["essay"].value == "Fresh draft"
        assert updated.proposed_answers["essay"].source is ApplyAnswerSource.AI
        assert updated.proposed_answers["email"].source is ApplyAnswerSource.MANUAL
        assert updated.status is ApplyRunStatus.READY_FOR_REVIEW

    def test_redraft_field_key_limits_scope(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        self._drafter(harness, json.dumps({"answers": {"essay": "Fresh"}}))
        updated = harness.service.redraft(run_id, field_key="essay")
        assert updated.proposed_answers["essay"].value == "Fresh"
        assert updated.proposed_answers["email"].source is ApplyAnswerSource.MANUAL

    def test_redraft_ineligible_field_key_is_noop(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        llm = self._drafter(harness, json.dumps({"answers": {"essay": "Fresh"}}))
        updated = harness.service.redraft(run_id, field_key="email")
        assert updated.proposed_answers["essay"].value == "Stale"
        assert llm.calls == []

    def test_redraft_rejects_non_review_status(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        run = harness.service.enqueue(app_id)
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.redraft(run.id)

    def test_redraft_requires_configured_drafter(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        with pytest.raises(ApplyRunConflictError, match="not configured"):
            harness.service.redraft(run_id)

    def test_redraft_missing_run(self, harness: ApplyHarness) -> None:
        with pytest.raises(LookupError):
            harness.service.redraft(ApplyRunId(999))
