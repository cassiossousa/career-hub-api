"""Application service: track job applications through the pipeline."""

from __future__ import annotations

from dataclasses import dataclass

from job_tracker_api.domain.application_events import (
    ApplicationEvent,
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationNotFoundError,
    ApplicationPatch,
    ApplicationRepository,
    ApplicationStatus,
)
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobNotFoundError,
    PortfolioNotFoundError,
)


@dataclass(frozen=True, slots=True)
class ApplicationServiceDeps:
    """Repositories wired into ``ApplicationService``."""

    applications: ApplicationRepository
    jobs: JobRepository
    portfolio: PortfolioRepository
    resumes: ResumeRepository
    events: ApplicationEventRepository


class ApplicationService:
    """Application service: validates job/portfolio existence on create."""

    def __init__(self, deps: ApplicationServiceDeps) -> None:
        self._applications = deps.applications
        self._jobs = deps.jobs
        self._portfolio = deps.portfolio
        self._resumes = deps.resumes
        self._events = deps.events

    def list_applications(
        self,
        *,
        filters: ApplicationFilter,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        return self._applications.list_by(filters=filters, limit=limit, offset=offset)

    def list_events(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[ApplicationEvent], int]:
        if self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        return self._events.list_by_application(application_id, limit=limit, offset=offset)

    def get_application(self, application_id: ApplicationId) -> Application:
        app = self._applications.get(application_id)
        if app is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        return app

    def create_application(self, draft: ApplicationDraft) -> Application:
        if self._jobs.get(draft.job_id) is None:
            raise JobNotFoundError(f"job {draft.job_id} not found")
        portfolio = self._portfolio.get()
        if portfolio is None:
            raise PortfolioNotFoundError("portfolio must exist before tracking applications")
        existing = self._applications.get_by_job(draft.job_id)
        if existing is not None:
            raise DuplicateJobError("job already has an application")
        created = self._applications.add(draft, portfolio.id)
        self._events.add(
            ApplicationEventDraft(
                application_id=created.id,
                kind=ApplicationEventKind.CREATED,
                payload={"status": created.status.value},
            )
        )
        self._freeze_resume_if_submitted(created.status, created.id)
        return created

    def update_application(
        self, application_id: ApplicationId, patch: ApplicationPatch
    ) -> Application:
        before = self._applications.get(application_id)
        if before is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        updated = self._applications.update(application_id, patch)
        if updated is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        self._record_changes(before, updated)
        if patch.status is not None:
            self._freeze_resume_if_submitted(updated.status, updated.id)
        return updated

    def _record_changes(self, before: Application, updated: Application) -> None:
        """Append timeline events for every field that actually changed."""
        if updated.status != before.status:
            self._events.add(
                ApplicationEventDraft(
                    application_id=updated.id,
                    kind=ApplicationEventKind.STATUS_CHANGED,
                    payload={"from": before.status.value, "to": updated.status.value},
                )
            )
        if updated.notes and updated.notes != before.notes:
            self._events.add(
                ApplicationEventDraft(
                    application_id=updated.id,
                    kind=ApplicationEventKind.NOTE_ADDED,
                    payload={},
                )
            )
        if updated.follow_up_at != before.follow_up_at:
            if updated.follow_up_at is None:
                self._events.add(
                    ApplicationEventDraft(
                        application_id=updated.id,
                        kind=ApplicationEventKind.FOLLOW_UP_CLEARED,
                        payload={},
                    )
                )
            else:
                self._events.add(
                    ApplicationEventDraft(
                        application_id=updated.id,
                        kind=ApplicationEventKind.FOLLOW_UP_SET,
                        payload={"at": updated.follow_up_at.isoformat()},
                    )
                )

    def _freeze_resume_if_submitted(
        self, status: ApplicationStatus, application_id: ApplicationId
    ) -> None:
        """Stamp ``submitted_at`` once the application leaves ``saved``."""
        if status is not ApplicationStatus.SAVED:
            self._resumes.mark_submitted(application_id)
