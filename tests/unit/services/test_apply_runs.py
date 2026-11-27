"""ApplyRunService tests: enqueue rules, review decisions, run reads."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.applications import (
    ApplicationNotFoundError,
    ApplicationStatus,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsInspection,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRunConflictError,
    ApplyRunPatch,
    ApplyRunStatus,
    AtsFetchError,
    AtsUnsupportedError,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    DomainValidationError,
)
from tests.support.fakes import job
from tests.support.fakes.llm import FakeLlmGateway

if TYPE_CHECKING:
    from tests.unit.services.conftest import ApplyHarness


class TestEnqueue:
    def test_enqueue_creates_queued_run_and_event(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        run = harness.service.enqueue(app_id)
        assert run.status is ApplyRunStatus.QUEUED
        assert run.provider is ApplyProvider.GREENHOUSE
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_ENQUEUED in kinds

    def test_enqueue_detects_unknown_provider(self, harness: ApplyHarness) -> None:
        harness.jobs.jobs = [job(7)]  # example.com url -> unknown
        app_id = harness.application()
        run = harness.service.enqueue(app_id)
        assert run.provider is ApplyProvider.UNKNOWN

    def test_enqueue_rejects_non_saved_application(self, harness: ApplyHarness) -> None:
        app_id = harness.application(status=ApplicationStatus.APPLIED)
        with pytest.raises(ApplyRunConflictError):
            harness.service.enqueue(app_id)

    def test_enqueue_rejects_active_duplicate(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        harness.service.enqueue(app_id)
        with pytest.raises(ApplyRunConflictError):
            harness.service.enqueue(app_id)

    def test_enqueue_missing_application(self, harness: ApplyHarness) -> None:
        with pytest.raises(ApplicationNotFoundError):
            harness.service.enqueue(ApplicationId(999))

    def test_enqueue_allows_new_run_after_terminal(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        run = harness.service.enqueue(app_id)
        harness.runs.update(run.id, ApplyRunPatch(status=ApplyRunStatus.FAILED))
        second = harness.service.enqueue(app_id)
        assert second.id != run.id


class TestReview:
    def test_approve_requires_answered_required_fields(self, harness: ApplyHarness) -> None:
        run = harness.inspected()  # no facts seeded -> required fields unanswered
        with pytest.raises(DomainValidationError, match="required fields unanswered"):
            harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)

    def test_edit_then_approve(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        edited = harness.service.review(
            run.id,
            action=ApplyReviewAction.EDIT,
            answers={"email": "me@x.com", "auth": "Yes"},
        )
        assert edited.proposed_answers["email"].source is ApplyAnswerSource.MANUAL
        approved = harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)
        assert approved.status is ApplyRunStatus.APPROVED
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_APPROVED in kinds

    def test_reject_skips(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        rejected = harness.service.review(run.id, action=ApplyReviewAction.REJECT, answers=None)
        assert rejected.status is ApplyRunStatus.SKIPPED
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_REJECTED in kinds

    def test_illegal_review_transition(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        run = harness.service.enqueue(app_id)
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)

    def test_edit_rejects_unknown_field(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        with pytest.raises(DomainValidationError, match="unknown form field"):
            harness.service.review(run.id, action=ApplyReviewAction.EDIT, answers={"nope": "x"})

    def test_edit_clears_answer_with_empty_string(self, harness: ApplyHarness) -> None:
        harness.seed_facts()
        run = harness.inspected()
        assert "email" in run.proposed_answers
        edited = harness.service.review(
            run.id, action=ApplyReviewAction.EDIT, answers={"email": "  "}
        )
        assert "email" not in edited.proposed_answers

    def test_retry_requeues_failed_run(self, harness: ApplyHarness) -> None:
        harness.ats.inspect_error = AtsFetchError("boom")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        run = harness.runs.runs[-1]
        assert run.status is ApplyRunStatus.FAILED
        retried = harness.service.review(run.id, action=ApplyReviewAction.RETRY, answers=None)
        assert retried.status is ApplyRunStatus.QUEUED

    def test_edit_on_needs_human_returns_to_review(
        self, harness: ApplyHarness, inspection: AtsInspection
    ) -> None:
        harness.ats.inspect_error = AtsUnsupportedError("captcha")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        run = harness.runs.runs[-1]
        assert run.status is ApplyRunStatus.NEEDS_HUMAN
        # needs_human runs have no form fields, so editing requires the run
        # to first carry schema — simulate by patching fields directly.
        harness.runs.update(
            run.id,
            ApplyRunPatch(
                status=ApplyRunStatus.NEEDS_HUMAN,
                form_fields=inspection.fields,
            ),
        )
        edited = harness.service.review(
            run.id, action=ApplyReviewAction.EDIT, answers={"email": "me@x.com"}
        )
        assert edited.status is ApplyRunStatus.READY_FOR_REVIEW
        assert edited.proposed_answers["email"].value == "me@x.com"

    def test_edit_rejects_terminal_run(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        harness.service.review(run.id, action=ApplyReviewAction.REJECT, answers=None)
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.review(run.id, action=ApplyReviewAction.EDIT, answers={"email": "x"})

    def test_approve_rejects_answer_outside_options(self, harness: ApplyHarness) -> None:
        harness.ats.inspection = AtsInspection(
            fields=(
                ApplyFormField(
                    key="country",
                    label="Country",
                    kind=ApplyFormFieldKind.SELECT,
                    required=True,
                    options=("US", "BR"),
                ),
            )
        )
        harness.seed_facts()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        run = harness.runs.runs[-1]
        with pytest.raises(DomainValidationError, match="allowed options"):
            harness.service.review(
                run.id,
                action=ApplyReviewAction.APPROVE,
                answers={"country": "Atlantis"},
            )

    def test_review_answers_over_max_rejected(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        too_many = {f"k{i}": "v" for i in range(201)}
        with pytest.raises(DomainValidationError, match="at most"):
            harness.service.review(run.id, action=ApplyReviewAction.EDIT, answers=too_many)


class TestMarkSubmitted:
    """``mark_submitted`` records the human's own submission — never an ATS call."""

    def test_mark_submitted_stamps_run(self, harness: ApplyHarness) -> None:
        run, _app_id = harness.approved()
        marked = harness.service.review(
            run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None
        )
        assert marked.status is ApplyRunStatus.SUBMITTED
        assert marked.submitted_at is not None
        assert marked.result == {"submittedBy": "manual"}
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_SUBMITTED in kinds

    def test_mark_submitted_advances_application(self, harness: ApplyHarness) -> None:
        run, app_id = harness.approved()
        harness.service.review(run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)
        application = harness.apps.get(app_id)
        assert application is not None
        assert application.status is ApplicationStatus.APPLIED
        assert application.applied_at is not None
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.STATUS_CHANGED in kinds

    def test_mark_submitted_requires_approved(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.review(run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)

    def test_mark_submitted_rejects_terminal_run(self, harness: ApplyHarness) -> None:
        run, _app_id = harness.approved()
        harness.service.review(run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)
        with pytest.raises(InvalidApplyRunTransitionError):
            harness.service.review(run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None)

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
        """Inspected run carrying one AI and one manual answer."""
        run = harness.inspected()
        harness.runs.update(
            run.id,
            ApplyRunPatch(
                proposed_answers={
                    "essay": ProposedAnswer("Stale", ApplyAnswerSource.AI, 0.6),
                    "email": ProposedAnswer("me@x.com", ApplyAnswerSource.MANUAL, 1.0),
                }
            ),
        )
        return run.id

    def test_redraft_replaces_ai_answers(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        harness.attach_redraft_drafter(
            FakeLlmGateway(json.dumps({"answers": {"essay": "Fresh draft"}}))
        )
        updated = harness.service.redraft(run_id)
        assert updated.proposed_answers["essay"].value == "Fresh draft"
        assert updated.proposed_answers["essay"].source is ApplyAnswerSource.AI
        assert updated.proposed_answers["email"].source is ApplyAnswerSource.MANUAL
        assert updated.status is ApplyRunStatus.READY_FOR_REVIEW

    def test_redraft_field_key_limits_scope(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        llm = FakeLlmGateway(json.dumps({"answers": {"essay": "Fresh"}}))
        harness.attach_redraft_drafter(llm)
        updated = harness.service.redraft(run_id, field_key="essay")
        assert updated.proposed_answers["essay"].value == "Fresh"
        assert updated.proposed_answers["email"].source is ApplyAnswerSource.MANUAL

    def test_redraft_ineligible_field_key_is_noop(self, harness: ApplyHarness) -> None:
        run_id = self._ai_run(harness)
        llm = FakeLlmGateway(json.dumps({"answers": {"essay": "Fresh"}}))
        harness.attach_redraft_drafter(llm)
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


class TestRunReads:
    def test_list_and_get(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        created = harness.service.enqueue(app_id)
        runs, total = harness.service.list_runs(
            status=None, application_id=None, limit=10, offset=0
        )
        assert total == 1
        assert runs[0].id == created.id
        fetched = harness.service.get_run(created.id)
        assert fetched.status is ApplyRunStatus.QUEUED

    def test_get_missing_raises(self, harness: ApplyHarness) -> None:
        with pytest.raises(LookupError):
            harness.service.get_run(ApplyRunId(999))
