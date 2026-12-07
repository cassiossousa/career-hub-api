"""ApplyRunProcessor inspection-budget tests (ADR 0034)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from job_tracker_api.domain.apply_forms import AtsInspection
from job_tracker_api.domain.apply_runs import ApplyRunStatus
from job_tracker_api.domain.validation import JobId
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from tests.support.fakes import job as make_job

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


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
