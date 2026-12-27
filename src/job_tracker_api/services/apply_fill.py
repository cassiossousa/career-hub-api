"""Browser-extension fill flow: plan payload, claim, and progress reports.

The extension (or a human doing copy-paste) consumes ``fill_plan`` — the
run plus a resolved apply URL and a flat canonical-slot value map.
``claim`` parks a run at ``filling`` while the extension drives the
employer's form; ``report`` folds per-field progress into
``result.fillReport`` and lands the run at ``filled`` (human submits) or
``needs_human`` (blocker). Submission itself stays manual — see ADR 0032
and ``.agents/context/0039-apply-fill-extension.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_fill import ApplyFillPlan, FillReport
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunNotFoundError,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    require_transition,
)
from job_tracker_api.domain.apply_slot_values import slot_values
from job_tracker_api.domain.apply_urls import apply_url_for
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFactRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import MAX_PAGE_SIZE, ApplyRunId, JobNotFoundError
from job_tracker_api.services.apply_basics import (
    PortfolioBasicsRequiredError,
    resolve_basics,
)
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService


def _report_patch(
    report: FillReport, merged_result: dict[str, object]
) -> tuple[ApplyRunPatch, ApplicationEventKind | None]:
    """Map a fill report to its run patch + audit event kind."""
    if report.blocker is not None:
        return (
            ApplyRunPatch(
                status=ApplyRunStatus.NEEDS_HUMAN,
                result=merged_result,
                error=report.blocker,
            ),
            ApplicationEventKind.APPLY_FILL_BLOCKED,
        )
    if report.done:
        return (
            ApplyRunPatch(status=ApplyRunStatus.FILLED, result=merged_result, clear_error=True),
            ApplicationEventKind.APPLY_FILL_COMPLETED,
        )
    return ApplyRunPatch(result=merged_result), None


@dataclass(frozen=True, slots=True)
class ApplyFillDeps:
    """Repositories wired into ``ApplyFillService``."""

    runs: ApplyRunRepository
    jobs: JobRepository
    facts: ProfileFactRepository
    resumes: ResumeRepository
    portfolio: PortfolioRepository
    events: ApplicationEventRepository
    salary: SalaryBenchmarkService


class ApplyFillService:
    """API-facing fill queue: plans, claims, and progress for the extension."""

    def __init__(self, deps: ApplyFillDeps) -> None:
        self._runs = deps.runs
        self._jobs = deps.jobs
        self._facts = deps.facts
        self._resumes = deps.resumes
        self._portfolio = deps.portfolio
        self._events = deps.events
        self._salary = deps.salary

    def fill_plan(self, run_id: ApplyRunId) -> ApplyFillPlan:
        """Return the run's fill payload; readable in any status."""
        run = self._get_run(run_id)
        return ApplyFillPlan(
            run=run,
            apply_url=self._apply_url(run),
            slots=self._slots(run),
        )

    def claim(self, run_id: ApplyRunId) -> ApplyFillPlan:
        """Claim a fillable run for the extension: -> ``filling``.

        Any fillable status may claim directly (``queued``,
        ``ready_for_review``, ``needs_human``, ``awaiting_fill``) - the
        inspection/review pipeline is not a prerequisite for browser
        fill, since the extension resolves answers from the fill-plan
        slots and the live DOM.
        """
        run = self._get_run(run_id)
        require_transition(run.status, ApplyRunStatus.FILLING)
        updated = self._runs.update(
            run.id, ApplyRunPatch(status=ApplyRunStatus.FILLING, clear_error=True)
        )
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run_id} not found")
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_FILL_STARTED,
                payload={"run_id": run.id},
            )
        )
        return ApplyFillPlan(
            run=updated,
            apply_url=self._apply_url(updated),
            slots=self._slots(updated),
        )

    def report(self, run_id: ApplyRunId, report: FillReport) -> ApplyRun:
        """Store extension progress; ``done`` -> ``filled``, blocker -> ``needs_human``."""
        run = self._get_run(run_id)
        if run.status is not ApplyRunStatus.FILLING:
            raise ApplyRunConflictError(
                f"apply run cannot report fill progress while {run.status.value}"
            )
        merged_result = {**dict(run.result or {}), "fillReport": report.to_json()}
        patch, kind = _report_patch(report, merged_result)
        updated = self._runs.update(run.id, patch)
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run_id} not found")
        if kind is not None:
            self._events.add(
                ApplicationEventDraft(
                    application_id=run.application_id,
                    kind=kind,
                    payload={"run_id": run.id},
                )
            )
        return updated

    def _get_run(self, run_id: ApplyRunId) -> ApplyRun:
        run = self._runs.get(run_id)
        if run is None:
            raise ApplyRunNotFoundError(f"apply run {run_id} not found")
        return run

    def _apply_url(self, run: ApplyRun) -> str:
        job = self._jobs.get(run.job_id)
        if job is None:
            raise JobNotFoundError(f"job {run.job_id} not found")
        return apply_url_for(run.provider, job.url)

    def _slots(self, run: ApplyRun) -> dict[str, str]:
        facts, _total = self._facts.list_all(category=None, limit=MAX_PAGE_SIZE, offset=0)
        values = slot_values(facts=facts, basics=self._basics(run))
        job = self._jobs.get(run.job_id)
        if job is not None:
            resolution = self._salary.resolve_salary_expectation(job=job, facts=facts)
            if resolution.value:
                values["salary_expectation"] = resolution.value
        return values

    def _basics(self, run: ApplyRun) -> PortfolioBasics | None:
        """Best-effort basics: facts alone still fill most slots."""
        try:
            return resolve_basics(self._resumes, self._portfolio, run.application_id)
        except PortfolioBasicsRequiredError:
            return None
