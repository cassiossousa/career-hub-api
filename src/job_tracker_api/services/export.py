"""Export service: bounded, deterministic application exports."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    Application,
    ApplicationFilter,
    ApplicationRepository,
)
from job_tracker_api.domain.export import (
    EXPORT_MAX_ROWS,
    ApplicationExportRow,
    ExportResult,
)
from job_tracker_api.domain.jobs import Job, JobRepository


class ExportService:
    """Assemble application+job export rows under a hard row cap."""

    def __init__(
        self,
        applications: ApplicationRepository,
        jobs: JobRepository,
    ) -> None:
        self._applications = applications
        self._jobs = jobs

    def export_applications(self, *, filters: ApplicationFilter) -> ExportResult:
        apps, total = self._applications.list_by(
            status=filters.status,
            job_id=filters.job_id,
            tag=filters.tag,
            follow_up=filters.follow_up,
            limit=EXPORT_MAX_ROWS,
            offset=0,
        )
        jobs_by_id = self._jobs.get_many(tuple(app.job_id for app in apps))
        rows = tuple(_to_export_row(app, jobs_by_id.get(app.job_id)) for app in apps)
        return ExportResult(rows=rows, truncated=total > len(rows))


def _to_export_row(app: Application, job: Job | None) -> ApplicationExportRow:
    return ApplicationExportRow(
        application_id=int(app.id),
        job_id=int(app.job_id),
        portfolio_id=int(app.portfolio_id),
        status=app.status.value,
        title=job.title if job is not None else "",
        company=job.company if job is not None else "",
        location=job.location if job is not None else "",
        url=job.url if job is not None else "",
        source=job.source.value if job is not None else "",
        applied_at=app.applied_at,
        follow_up_at=app.follow_up_at,
        tags=app.tags,
        notes=app.notes,
        status_changed_at=app.status_changed_at,
        created_at=app.created_at,
        updated_at=app.updated_at,
    )
