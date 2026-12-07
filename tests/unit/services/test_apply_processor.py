"""ApplyRunProcessor tests: ATS inspect worker step.

There is no submit step — approved runs wait for the human to submit on
the employer site (ADR 0032).
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunStatus,
    AtsFetchError,
    AtsUnsupportedError,
)
from job_tracker_api.domain.cover_letters import CoverLetterDraft
from job_tracker_api.domain.job_documents import JobPatch
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.profile_facts import FactCategory, ProfileFactDraft
from job_tracker_api.domain.validation import JobId
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from tests.support.fakes import job as make_job
from tests.support.fakes import job_draft
from tests.support.fakes.llm import FakeLlmGateway

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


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

    def _salary_inspection(self) -> AtsInspection:
        return AtsInspection(fields=(ApplyFormField(key="salary", label="Salary expectation"),))

    def _inspect_with_salary_field(self, harness: ApplyHarness) -> ApplyRun:
        harness.ats.inspection = self._salary_inspection()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        return run

    def test_inspect_proposes_salary_from_job_range(self, harness: ApplyHarness) -> None:
        harness.jobs.update(JobId(7), JobPatch(salary_min=5000, salary_max=8000))
        run = self._inspect_with_salary_field(harness)
        answer = run.proposed_answers["salary"]
        assert answer.value == "R$ 5.000 - R$ 8.000"
        assert answer.source is ApplyAnswerSource.JOB
        assert answer.confidence == 0.95

    def test_inspect_salary_fact_wins_over_job_range(self, harness: ApplyHarness) -> None:
        harness.jobs.update(JobId(7), JobPatch(salary_min=5000, salary_max=8000))
        harness.facts.upsert(
            ProfileFactDraft(
                key="salary_expectation",
                category=FactCategory.COMPENSATION,
                value="20000",
            )
        )
        run = self._inspect_with_salary_field(harness)
        answer = run.proposed_answers["salary"]
        assert answer.value == "20000"
        assert answer.source is ApplyAnswerSource.FACT

    def test_inspect_proposes_salary_from_benchmark(self, harness: ApplyHarness) -> None:
        fresh = datetime.now(UTC)
        for index, (low, high) in enumerate([(4000, 6000), (6000, 8000), (8000, 10000)], start=20):
            harness.jobs.add(
                replace(
                    job_draft(),
                    url=f"https://peer.example.com/{index}",
                    salary_min=low,
                    salary_max=high,
                    salary_period=SalaryPeriod.MONTHLY,
                    posted_at=fresh,
                )
            )
        run = self._inspect_with_salary_field(harness)
        answer = run.proposed_answers["salary"]
        assert answer.value == "7000"
        assert answer.source is ApplyAnswerSource.AI
        assert answer.confidence == 0.85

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

    def test_inspect_unsupported_uses_generic_checklist(self, harness: ApplyHarness) -> None:
        """Unsupported providers still get a reviewable packet (ADR 0037)."""
        harness.ats.inspect_error = AtsUnsupportedError("no adapter")
        harness.seed_facts()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        assert run.error is None
        assert run.result == {"formSource": "generic"}
        keys = [field.key for field in run.form_fields]
        assert "email" in keys
        assert "why_us" in keys
        assert "resume" in keys
        assert run.proposed_answers["email"].value == "ada@example.com"
        # The deterministic cover-letter fallback still fires: the generic
        # form carries an unanswered cover-letter upload field.
        assert "cover_letter.txt" in run.artifacts

    def test_inspect_empty_fields_uses_generic_checklist(self, harness: ApplyHarness) -> None:
        harness.ats.inspection = AtsInspection(fields=())
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
        assert run.result == {"formSource": "generic"}
        assert run.form_fields

    def test_inspect_supported_leaves_result_unset(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        assert run.result is None

    def test_inspect_fetch_error_fails(self, harness: ApplyHarness) -> None:
        harness.ats.inspect_error = AtsFetchError("boom")
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.FAILED
        assert run.error == "boom"

    def test_approved_runs_are_never_claimed(self, harness: ApplyHarness) -> None:
        """Failsafe: the worker has no submit step, so approved runs park."""
        harness.approved()
        assert harness.processor.inspect_next() is None
        run = harness.runs.runs[-1]
        assert run.status is ApplyRunStatus.APPROVED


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


class TestInspectBudget:
    """Daily inspection caps defer runs back to queued (ADR 0034)."""

    def test_exhausted_budget_requeues_without_inspecting(
        self, harness: ApplyHarness, inspection: AtsInspection
    ) -> None:
        harness.attach_limiter(ApplyInspectLimiter(global_daily=1, domain_daily=0))
        harness.ats.inspection = inspection
        harness.jobs.jobs.append(replace(make_job(8), url="https://example.com/j8"))
        for job_id in (JobId(7), JobId(8)):
            app_id = harness.application(job_id=job_id)
            harness.service.enqueue(app_id)
        first = harness.processor.inspect_next()
        assert first is not None
        assert first.status is ApplyRunStatus.READY_FOR_REVIEW
        assert harness.processor.inspect_next() is None
        deferred = harness.runs.runs[-1]
        assert deferred.status is ApplyRunStatus.QUEUED
        assert len(harness.ats.inspect_calls) == 1

    def test_unlimited_processor_ignores_budget(self, harness: ApplyHarness) -> None:
        """Default wiring (no limiter) keeps draining the whole queue."""
        harness.inspected()
        harness.jobs.jobs.append(replace(make_job(8), url="https://example.com/j8"))
        app_id = harness.application(job_id=JobId(8))
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert run.status is ApplyRunStatus.READY_FOR_REVIEW
