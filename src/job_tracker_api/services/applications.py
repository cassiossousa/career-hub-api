"""Application service: track job applications through the pipeline."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationNotFoundError,
    ApplicationPatch,
    ApplicationRepository,
)
from job_tracker_api.domain.jobs import JobRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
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
    ) -> None:
        self._applications = applications
        self._jobs = jobs
        self._portfolio = portfolio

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
        return self._applications.add(draft, portfolio.id)

    def update_application(
        self, application_id: ApplicationId, patch: ApplicationPatch
    ) -> Application:
        updated = self._applications.update(application_id, patch)
        if updated is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        return updated
