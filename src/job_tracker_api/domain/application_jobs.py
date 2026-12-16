"""Cross-entity lookup: resolve an application together with its job."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    Application,
    ApplicationNotFoundError,
    ApplicationRepository,
)
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.validation import ApplicationId, JobNotFoundError


def resolve_application_job(
    applications: ApplicationRepository,
    jobs: JobRepository,
    application_id: ApplicationId,
) -> tuple[Application, Job]:
    """Return the application and its job, or raise the domain not-found errors."""
    application = applications.get(application_id)
    if application is None:
        raise ApplicationNotFoundError(f"application {application_id} not found")
    job = jobs.get(application.job_id)
    if job is None:
        raise JobNotFoundError(f"job {application.job_id} not found")
    return application, job
