"""Job service: list/get/create/update/stats with preset-profile merging."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.applications import Application, ApplicationRepository
from job_tracker_api.domain.job_dedup import DuplicateGroup, find_duplicate_groups
from job_tracker_api.domain.jobs import (
    Job,
    JobDraft,
    JobFilter,
    JobPatch,
    JobRepository,
    JobStats,
)
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    JobId,
    JobNotFoundError,
)

PRESET_PROFILE = "profile"
MAX_DUPLICATE_SCAN = 500


class JobService:
    """Application service for job postings."""

    def __init__(
        self,
        jobs: JobRepository,
        portfolio: PortfolioRepository,
        applications: ApplicationRepository,
    ) -> None:
        self._jobs = jobs
        self._portfolio = portfolio
        self._applications = applications

    def list_jobs(
        self,
        *,
        filters: JobFilter,
        limit: int,
        offset: int,
        preset: str | None = None,
    ) -> tuple[list[Job], int]:
        if preset == PRESET_PROFILE:
            filters = self._merge_profile_filters(filters)
        jobs, total = self._jobs.list_filtered(filters=filters, limit=limit, offset=offset)
        return self._with_applications(jobs), total

    def get_job(self, job_id: JobId) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return self._with_application(job)

    def create_job(self, draft: JobDraft) -> Job:
        existing = self._jobs.find_by_dedup(
            source=draft.source, external_id=draft.external_id, url=draft.url
        )
        if existing is not None:
            raise DuplicateJobError("job already exists")
        return self._jobs.add(draft)

    def update_job(self, job_id: JobId, patch: JobPatch) -> Job:
        updated = self._jobs.update(job_id, patch)
        if updated is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return self._with_application(updated)

    def _with_applications(self, jobs: list[Job]) -> list[Job]:
        refs = self._applications.list_by_job_ids(tuple(job.id for job in jobs))
        if not refs:
            return jobs
        return [self._apply_ref(job, refs.get(job.id)) for job in jobs]

    def _with_application(self, job: Job) -> Job:
        return self._apply_ref(job, self._applications.get_by_job(job.id))

    @staticmethod
    def _apply_ref(job: Job, application: Application | None) -> Job:
        if application is None:
            return job
        return replace(
            job,
            application_id=application.id,
            application_status=application.status,
        )

    def stats(self) -> JobStats:
        return self._jobs.stats()

    def find_duplicates(self, *, limit: int) -> tuple[DuplicateGroup, ...]:
        """Advisory cross-source duplicate scan over the newest ``limit`` jobs."""
        if not 1 <= limit <= MAX_DUPLICATE_SCAN:
            raise DomainValidationError(f"limit must be between 1 and {MAX_DUPLICATE_SCAN}")
        jobs, _ = self._jobs.list_filtered(filters=JobFilter(), limit=limit, offset=0)
        return find_duplicate_groups(jobs)

    def _merge_profile_filters(self, filters: JobFilter) -> JobFilter:
        portfolio = self._portfolio.get()
        if portfolio is None:
            return filters
        rules = portfolio.filters
        levels = filters.levels
        if filters.level is None and not levels:
            levels = rules.levels
        areas = filters.areas
        if filters.area is None and not areas:
            areas = rules.areas
        locations = filters.locations
        if filters.location is None and not locations:
            locations = rules.locations
        remote_only = filters.remote_only
        if remote_only is None and rules.remote_only:
            remote_only = True
        if (
            levels == filters.levels
            and areas == filters.areas
            and locations == filters.locations
            and remote_only == filters.remote_only
        ):
            return filters
        return JobFilter(
            source=filters.source,
            level=filters.level,
            levels=levels,
            area=filters.area,
            areas=areas,
            location=filters.location,
            locations=locations,
            remote_only=remote_only,
            max_age_days=filters.max_age_days,
            tag=filters.tag,
            sort=filters.sort,
        )
