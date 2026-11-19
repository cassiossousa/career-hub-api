"""Application service: track job applications through the pipeline."""

from __future__ import annotations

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


class ApplicationService:
    """Application service: validates job/portfolio existence on create."""

    def __init__(
        self,
        applications: ApplicationRepository,
        jobs: JobRepository,
        portfolio: PortfolioRepository,
        resumes: ResumeRepository,
    ) -> None:
        self._applications = applications
        self._jobs = jobs
        self._portfolio = portfolio
        self._resumes = resumes

    def list_applications(
        self,
        *,
        filters: ApplicationFilter,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        return self._applications.list_by(
            status=filters.status,
            job_id=filters.job_id,
            limit=limit,
            offset=offset,
        )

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
        self._freeze_resume_if_submitted(created.status, created.id)
        return created

    def update_application(
        self, application_id: ApplicationId, patch: ApplicationPatch
    ) -> Application:
        updated = self._applications.update(application_id, patch)
        if updated is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        if patch.status is not None:
            self._freeze_resume_if_submitted(updated.status, updated.id)
        return updated

    def _freeze_resume_if_submitted(
        self, status: ApplicationStatus, application_id: ApplicationId
    ) -> None:
        """Stamp ``submitted_at`` once the application leaves ``saved``."""
        if status is not ApplicationStatus.SAVED:
            self._resumes.mark_submitted(application_id)
