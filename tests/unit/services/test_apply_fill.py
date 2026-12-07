"""ApplyFillService: plan payload, extension claim, and progress reports."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from job_tracker_api.domain.apply_fill import FillFieldReport, FillReport
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.profile_facts import FactCategory, ProfileFactDraft
from job_tracker_api.domain.validation import DomainValidationError, JobId
from job_tracker_api.services.apply_fill import ApplyFillDeps, ApplyFillService
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from tests.support.fakes.builders import job

from .apply_harness import make_inspection

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


def _service(harness: ApplyHarness) -> ApplyFillService:
    return ApplyFillService(
        ApplyFillDeps(
            runs=harness.runs,
            jobs=harness.jobs,
            facts=harness.facts,
            resumes=harness.resumes,
            portfolio=harness.portfolio,
            events=harness.events,
            salary=SalaryBenchmarkService(harness.jobs, harness.apps),
        )
    )


def _solides_job() -> Job:
    return replace(job(8), url="https://acme.vagas.solides.com.br/vaga/952113")


def _awaiting_fill(harness: ApplyHarness) -> ApplyRun:
    """Enqueue + inspect a Sólides run and hand it to the extension."""
    harness.jobs.jobs.append(_solides_job())
    harness.seed_facts()
    harness.ats.inspection = make_inspection()
    app_id = harness.application(job_id=JobId(8))
    harness.service.enqueue(app_id)
    harness.processor.inspect_next()
    run = harness.runs.runs[-1]
    return harness.service.review(
        run.id, action=ApplyReviewAction.FILL_WITH_EXTENSION, answers=None
    )


class TestFillPlan:
    def test_plan_resolves_solides_apply_url(self, harness: ApplyHarness) -> None:
        harness.jobs.jobs.append(_solides_job())
        harness.seed_facts()
        harness.ats.inspection = make_inspection()
        app_id = harness.application(job_id=JobId(8))
        harness.service.enqueue(app_id)
        harness.processor.inspect_next()
        run = harness.runs.runs[-1]

        plan = _service(harness).fill_plan(run.id)

        assert plan.apply_url == ("https://perfil.vagas.solides.com.br/curriculo?vacancyId=952113")
        assert plan.slots["email"] == "ada@example.com"
        assert plan.slots["work_authorization"] == "Yes"

    def test_plan_non_solides_returns_job_url(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        plan = _service(harness).fill_plan(run.id)
        assert plan.apply_url == "https://boards.greenhouse.io/acme/jobs/42"


class TestClaim:
    def test_claim_parks_run_at_filling(self, harness: ApplyHarness) -> None:
        run = _awaiting_fill(harness)
        plan = _service(harness).claim(run.id)
        assert plan.run.status is ApplyRunStatus.FILLING
        stored = harness.runs.get(run.id)
        assert stored is not None
        assert stored.status is ApplyRunStatus.FILLING

    def test_claim_rejects_non_awaiting_run(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        with pytest.raises(InvalidApplyRunTransitionError):
            _service(harness).claim(run.id)


class TestReport:
    def _filling(self, harness: ApplyHarness) -> ApplyRun:
        run = _awaiting_fill(harness)
        _service(harness).claim(run.id)
        return run

    def test_progress_report_stays_filling(self, harness: ApplyHarness) -> None:
        run = self._filling(harness)
        updated = _service(harness).report(
            run.id,
            FillReport(
                filled=(FillFieldReport(key="email", label="Email"),),
                page_count=1,
                current_url="https://perfil.vagas.solides.com.br/curriculo",
            ),
        )
        assert updated.status is ApplyRunStatus.FILLING
        result = updated.result or {}
        stored_report = result["fillReport"]
        assert isinstance(stored_report, dict)
        assert stored_report["filled"] == [{"key": "email", "label": "Email"}]
        assert stored_report["pageCount"] == 1

    def test_done_report_parks_at_filled(self, harness: ApplyHarness) -> None:
        run = self._filling(harness)
        updated = _service(harness).report(
            run.id,
            FillReport(
                filled=(FillFieldReport(key="email", label="Email"),),
                done=True,
            ),
        )
        assert updated.status is ApplyRunStatus.FILLED

    def test_blocker_report_parks_at_needs_human(self, harness: ApplyHarness) -> None:
        run = self._filling(harness)
        updated = _service(harness).report(
            run.id,
            FillReport(blocker="login required", done=False),
        )
        assert updated.status is ApplyRunStatus.NEEDS_HUMAN
        assert updated.error == "login required"

    def test_report_rejects_non_filling_run(self, harness: ApplyHarness) -> None:
        run = _awaiting_fill(harness)
        with pytest.raises(ApplyRunConflictError):
            _service(harness).report(run.id, FillReport(done=True))

    def test_filled_run_can_be_marked_submitted(self, harness: ApplyHarness) -> None:
        run = self._filling(harness)
        _service(harness).report(run.id, FillReport(done=True))
        submitted = harness.service.review(
            run.id, action=ApplyReviewAction.MARK_SUBMITTED, answers=None
        )
        assert submitted.status is ApplyRunStatus.SUBMITTED


class TestSalaryExpectationSlot:
    """``salary_expectation`` slot: fact > job range > benchmark P50."""

    def _peer(self, job_id: int, low: int, high: int) -> Job:
        return replace(
            job(job_id),
            salary_min=low,
            salary_max=high,
            currency="BRL",
            salary_period=SalaryPeriod.MONTHLY,
            posted_at=datetime.now(UTC),
        )

    def test_job_disclosed_range_fills_slot(self, harness: ApplyHarness) -> None:
        harness.jobs.jobs[0] = replace(
            harness.jobs.jobs[0],
            salary_min=4000,
            salary_max=6000,
            salary_period=SalaryPeriod.MONTHLY,
        )
        run = harness.inspected()
        plan = _service(harness).fill_plan(run.id)
        assert plan.slots["salary_expectation"] == "R$ 4.000 - R$ 6.000"

    def test_compensation_fact_wins_over_job_range(self, harness: ApplyHarness) -> None:
        harness.jobs.jobs[0] = replace(
            harness.jobs.jobs[0],
            salary_min=4000,
            salary_max=6000,
            salary_period=SalaryPeriod.MONTHLY,
        )
        harness.facts.upsert(
            ProfileFactDraft(
                key="salary_expectation",
                category=FactCategory.COMPENSATION,
                value="R$ 99.000",
            )
        )
        run = harness.inspected()
        plan = _service(harness).fill_plan(run.id)
        assert plan.slots["salary_expectation"] == "R$ 99.000"

    def test_benchmark_p50_fills_slot_without_job_salary(self, harness: ApplyHarness) -> None:
        harness.jobs.jobs.extend(self._peer(i, 4500, 5500) for i in range(20, 24))
        run = harness.inspected()
        plan = _service(harness).fill_plan(run.id)
        # Peer midpoints are all 5000 monthly BRL; plain style emits bare digits.
        assert plan.slots["salary_expectation"] == "5000"

    def test_no_data_leaves_slot_empty(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        plan = _service(harness).fill_plan(run.id)
        assert "salary_expectation" not in plan.slots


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
        "`inspected()` leaves required fields unanswered without facts."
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
