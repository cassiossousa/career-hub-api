"""Apply-run service: enqueue, list/get, review delegation, artifact reads.

Worker-facing inspect/submit steps live in ``services/apply_processor.py``;
this class is what the API routes depend on. See ADR 0029.
"""

from __future__ import annotations

from collections.abc import Mapping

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
    ApplyRunRepository,
    ApplyRunStatus,
)
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    JobNotFoundError,
)
from job_tracker_api.services.apply_review import ApplyRunReviewer


class ApplyRunService:
    """API-facing apply queue: enqueue runs and apply human review decisions."""

    def __init__(
        self,
        runs: ApplyRunRepository,
        applications: ApplicationRepository,
        jobs: JobRepository,
        events: ApplicationEventRepository,
    ) -> None:
        self._runs = runs
        self._applications = applications
        self._jobs = jobs
        self._events = events
        self._reviewer = ApplyRunReviewer(runs, events)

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
        """Apply a human decision: approve / reject / edit answers / retry."""
        run = self.get_run(run_id)
        return self._reviewer.decide(run, action=action, answers=answers)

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
