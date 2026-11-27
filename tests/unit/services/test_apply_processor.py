"""ApplyRunProcessor tests: ATS inspect/submit worker steps."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.applications import ApplicationStatus
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsInspection,
    AtsSubmitResult,
)
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRunStatus,
    AtsFetchError,
    AtsUnsupportedError,
)
from job_tracker_api.domain.cover_letters import CoverLetterDraft
from tests.support.fakes.llm import FakeLlmGateway

if TYPE_CHECKING:
    from tests.unit.services.conftest import ApplyHarness


class TestInspect:
    def test_inspect_proposes_answers(self, harness: ApplyHarness) -> None:
        harness.seed_facts()
        run = harness.inspected()
        answers = run.proposed_answers
        assert answers["email"].value == "ada@example.com"
        assert answers["email"].source is ApplyAnswerSource.FACT
        assert answers["auth"].value == "Yes"
        assert "essay" not in answers
        assert [f.key for f in run.form_fields] == ["email", "auth", "essay"]
        assert harness.ats.inspect_calls[0][0] is ApplyProvider.GREENHOUSE

    def test_inspect_proposes_unmapped_as_needs_input(
        self, harness: ApplyHarness, inspection: AtsInspection
    ) -> None:
        harness.ats.inspection = inspection
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        # required fields exist but no facts seeded -> nothing auto-answered
        assert "essay" not in run.proposed_answers

    def test_inspect_without_queue_returns_none(self, harness: ApplyHarness) -> None:
        assert harness.processor.inspect_next() is None

    def test_inspect_unsupported_parks_needs_human(self, harness: ApplyHarness) -> None:
        harness.ats.inspect_error = AtsUnsupportedError("no adapter")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.NEEDS_HUMAN
        assert run.error == "no adapter"

    def test_inspect_fetch_error_fails(self, harness: ApplyHarness) -> None:
        harness.ats.inspect_error = AtsFetchError("boom")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.FAILED
        assert run.error == "boom"


class TestSubmit:
    def test_submit_marks_submitted(self, harness: ApplyHarness) -> None:
        run, _app_id = harness.approved()
        submitted = harness.processor.submit_next()
        assert submitted is not None
        assert submitted.status is ApplyRunStatus.SUBMITTED
        assert submitted.submitted_at is not None
        assert submitted.result == {"confirmation": "ok"}
        assert len(harness.ats.submit_calls) == 1
        _provider, _url, answers, _files = harness.ats.submit_calls[0]
        assert answers["email"] == "me@x.com"
        assert "essay" not in answers
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_SUBMITTED in kinds
        assert run.id == submitted.id

    def test_submit_advances_application_to_applied(self, harness: ApplyHarness) -> None:
        _run, app_id = harness.approved()
        harness.processor.submit_next()
        application = harness.apps.get(app_id)
        assert application is not None
        assert application.status is ApplicationStatus.APPLIED
        assert application.applied_at is not None
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.STATUS_CHANGED in kinds

    def test_submit_rejection_fails(self, harness: ApplyHarness) -> None:
        harness.approved()
        harness.ats.submit_result = AtsSubmitResult(submitted=False, error="invalid email")
        run = harness.processor.submit_next()
        assert run is not None
        assert run.status is ApplyRunStatus.FAILED
        assert run.error == "invalid email"

    def test_submit_unsupported_needs_human(self, harness: ApplyHarness) -> None:
        harness.approved()
        harness.ats.submit_error = AtsUnsupportedError("captcha")
        run = harness.processor.submit_next()
        assert run is not None
        assert run.status is ApplyRunStatus.NEEDS_HUMAN

    def test_submit_without_approved_returns_none(self, harness: ApplyHarness) -> None:
        assert harness.processor.submit_next() is None


def _cover_inspection() -> AtsInspection:
    return AtsInspection(
        fields=(
            ApplyFormField(key="email", label="Email", required=True),
            ApplyFormField(key="cover", label="Cover letter", kind=ApplyFormFieldKind.FILE),
        )
    )


class TestCoverLetterDraft:
    def test_inspect_drafts_letter_answer_and_artifact(self, harness: ApplyHarness) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "Dear Acme, I am excited."}))
        harness.attach_drafter(llm)
        harness.ats.inspection = _cover_inspection()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        answer = run.proposed_answers["cover"]
        assert answer.source is ApplyAnswerSource.AI
        assert answer.value == "cover_letter.txt"
        preview = run.artifacts["cover_letter.txt"]
        assert isinstance(preview, dict)
        assert preview["text"] == "Dear Acme, I am excited."
        kinds = [e.kind for e in harness.events.events]
        assert ApplicationEventKind.APPLY_LLM_DRAFT in kinds

    def test_submit_uses_drafted_letter_artifact(self, harness: ApplyHarness) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "Dear Acme"}))
        harness.attach_drafter(llm)
        harness.ats.inspection = _cover_inspection()
        harness.ats.submit_result = AtsSubmitResult(submitted=True, confirmation="ok")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        run = harness.runs.runs[-1]
        harness.service.review(run.id, action=ApplyReviewAction.EDIT, answers={"email": "me@x.com"})
        harness.service.review(run.id, action=ApplyReviewAction.APPROVE, answers=None)
        submitted = harness.processor.submit_next()
        assert submitted is not None
        assert submitted.status is ApplyRunStatus.SUBMITTED
        _provider, _url, answers, files = harness.ats.submit_calls[0]
        assert answers["cover"] == "cover_letter.txt"
        assert files["cover_letter.txt"].data == b"Dear Acme"

    def test_persisted_cover_letter_wins_over_draft(self, harness: ApplyHarness) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "AI letter"}))
        harness.attach_drafter(llm)
        app_id = harness.application()
        harness.letters.upsert(
            CoverLetterDraft(application_id=app_id, locale="en", body_text="Stored letter")
        )
        harness.ats.inspection = _cover_inspection()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        answer = run.proposed_answers["cover"]
        assert answer.source is ApplyAnswerSource.COVER_LETTER
        assert answer.value == "cover_letter.txt"
        preview = run.artifacts["cover_letter.txt"]
        assert isinstance(preview, dict)
        assert preview["text"] == "Stored letter"
        assert llm.calls == []
