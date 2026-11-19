"""Job service: list/get/create/update/stats with preset-profile merging."""

from __future__ import annotations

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
    DuplicateJobError,
    JobId,
    JobNotFoundError,
)

PRESET_PROFILE = "profile"


class JobService:
    """Application service for job postings."""

    def __init__(self, jobs: JobRepository, portfolio: PortfolioRepository) -> None:
        self._jobs = jobs
        self._portfolio = portfolio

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
        return self._jobs.list_filtered(filters=filters, limit=limit, offset=offset)

    def get_job(self, job_id: JobId) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return job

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
        return updated

    def stats(self) -> JobStats:
        return self._jobs.stats()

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
            min_match_score=filters.min_match_score,
            max_age_days=filters.max_age_days,
            sort=filters.sort,
        )
