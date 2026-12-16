"""Apply-run service: enqueue, list/get, review delegation, artifact reads.

Worker-facing inspect/submit steps live in ``services/apply_processor.py``;
this class is what the API routes depend on. See ADR 0029.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.applications import (
    ApplicationNotFoundError,
    ApplicationRepository,
    ApplicationStatus,
)
from job_tracker_api.domain.apply_forms import detect_provider
from job_tracker_api.domain.apply_runs import (
    ApplyReviewAction,
    ApplyRun,
    ApplyRunConflictError,
    ApplyRunDraft,
    ApplyRunNotFoundError,
    ApplyRunPatch,
    ApplyRunRepository,
    ApplyRunStatus,
    InvalidApplyRunTransitionError,
)
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.profile_facts import ProfileFactRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import (
    MAX_PAGE_SIZE,
    ApplicationId,
    ApplyRunId,
    JobNotFoundError,
)
from job_tracker_api.services.apply_llm import AnswerDraftRequest, ApplyAnswerDrafter
from job_tracker_api.services.apply_review import ApplyRunReviewer

_REVIEW_STATUSES = frozenset({ApplyRunStatus.READY_FOR_REVIEW, ApplyRunStatus.NEEDS_HUMAN})


@dataclass(frozen=True, slots=True)
class ApplyRunServiceDeps:
    """Repositories wired into ``ApplyRunService``."""

    runs: ApplyRunRepository
    applications: ApplicationRepository
    jobs: JobRepository
    resumes: ResumeRepository
    events: ApplicationEventRepository
    facts: ProfileFactRepository | None = None
    answer_drafter: ApplyAnswerDrafter | None = None


class ApplyRunService:
    """API-facing apply queue: enqueue runs and apply human review decisions."""

    def __init__(self, deps: ApplyRunServiceDeps) -> None:
        self._runs = deps.runs
        self._applications = deps.applications
        self._jobs = deps.jobs
        self._events = deps.events
        self._facts = deps.facts
        self._answer_drafter = deps.answer_drafter
        self._reviewer = ApplyRunReviewer(deps.runs, deps.applications, deps.resumes, deps.events)

    def enqueue(self, application_id: ApplicationId) -> ApplyRun:
        """Queue an apply run for a ``saved`` application (one active at a time)."""
        application = self._applications.get(application_id)
        if application is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        if application.status is not ApplicationStatus.SAVED:
            raise ApplyRunConflictError("only saved applications can be queued for auto-apply")
        job = self._jobs.get(application.job_id)
        if job is None:
            raise JobNotFoundError(f"job {application.job_id} not found")
        if self._runs.get_active_for_application(application_id) is not None:
            raise ApplyRunConflictError("application already has an active apply run")
        provider = detect_provider(job.url)
        run = self._runs.add(
            ApplyRunDraft(
                application_id=application_id,
                job_id=application.job_id,
                provider=provider,
            )
        )
        self._events.add(
            ApplicationEventDraft(
                application_id=application_id,
                kind=ApplicationEventKind.APPLY_ENQUEUED,
                payload={"run_id": run.id, "provider": provider.value},
            )
        )
        return run

    def list_runs(
        self,
        *,
        status: ApplyRunStatus | None,
        application_id: ApplicationId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplyRun], int]:
        return self._runs.list_by(
            status=status, application_id=application_id, limit=limit, offset=offset
        )

    def get_run(self, run_id: ApplyRunId) -> ApplyRun:
        run = self._runs.get(run_id)
        if run is None:
            raise ApplyRunNotFoundError(f"apply run {run_id} not found")
        return run

    def review(
        self,
        run_id: ApplyRunId,
        *,
        action: ApplyReviewAction,
        answers: Mapping[str, str] | None,
    ) -> ApplyRun:
        """Apply a human decision: approve / reject / edit / retry / mark_submitted."""
        run = self.get_run(run_id)
        return self._reviewer.decide(run, action=action, answers=answers)

    def redraft(self, run_id: ApplyRunId, *, field_key: str | None = None) -> ApplyRun:
        """Re-draft AI answers for a run awaiting human review.

        Only ``ai``-sourced answers on LLM-eligible fields are replaced;
        the run's status is unchanged. ``field_key`` narrows the redraft
        to one field. Returns the run untouched when the drafter is not
        configured, the LLM call fails, or nothing changed.
        """
        run = self.get_run(run_id)
        drafter, request = self._draft_request(run)
        answers = drafter.redraft(request, field_key=field_key)
        if answers == dict(run.proposed_answers):
            return run
        updated = self._runs.update(run.id, ApplyRunPatch(proposed_answers=answers))
        if updated is None:
            raise ApplyRunNotFoundError(f"apply run {run.id} not found")
        return updated

    def _draft_request(self, run: ApplyRun) -> tuple[ApplyAnswerDrafter, AnswerDraftRequest]:
        """Build the redraft request, enforcing review status + wiring."""
        if run.status not in _REVIEW_STATUSES:
            raise InvalidApplyRunTransitionError(
                f"apply run cannot be redrafted while {run.status.value}"
            )
        if self._answer_drafter is None or self._facts is None:
            raise ApplyRunConflictError("LLM answer drafting is not configured")
        job = self._jobs.get(run.job_id)
        if job is None:
            raise JobNotFoundError(f"job {run.job_id} not found")
        facts, _total = self._facts.list_all(category=None, limit=MAX_PAGE_SIZE, offset=0)
        return self._answer_drafter, AnswerDraftRequest(
            run=run,
            job=job,
            fields=run.form_fields,
            answers=dict(run.proposed_answers),
            facts=facts,
        )

    def get_artifact(self, run_id: ApplyRunId, name: str) -> dict[str, str]:
        """Return one stored artifact preview for the review UI."""
        run = self.get_run(run_id)
        artifact = run.artifacts.get(name)
        if not isinstance(artifact, dict):
            raise ApplyRunNotFoundError(f"artifact {name!r} not found on apply run {run_id}")
        content_type = artifact.get("contentType")
        text = artifact.get("text")
        if not isinstance(content_type, str) or not isinstance(text, str):
            raise ApplyRunNotFoundError(f"artifact {name!r} not found on apply run {run_id}")
        return {"contentType": content_type, "text": text}
