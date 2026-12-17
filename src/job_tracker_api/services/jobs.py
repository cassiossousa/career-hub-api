"""Job service: list/get/create/update/stats plus user annotations."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from job_tracker_api.domain.applications import Application, ApplicationRepository
from job_tracker_api.domain.job_dedup import DuplicateGroup, find_duplicate_groups
from job_tracker_api.domain.job_notes import (
    JobNote,
    JobNoteDraft,
    JobNoteNotFoundError,
    JobNoteRepository,
)
from job_tracker_api.domain.jobs import (
    Job,
    JobDraft,
    JobFilter,
    JobPatch,
    JobRepository,
    JobStats,
)
from job_tracker_api.domain.portfolio import PortfolioFilters, PortfolioRepository
from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    JobId,
    JobNoteId,
    JobNotFoundError,
)

PRESET_PROFILE = "profile"
MAX_DUPLICATE_SCAN = 500


def _inherit[T](
    items: tuple[T, ...], singular: object | None, fallback: tuple[T, ...]
) -> tuple[T, ...]:
    """Whitelist values apply only when neither the list nor singular param is set."""
    if singular is None and not items:
        return fallback
    return items


def _inherit_remote_only(filters: JobFilter, rules: PortfolioFilters) -> bool | None:
    if filters.remote_only is None and rules.remote_only:
        return True
    return filters.remote_only


class JobService:
    """Application service for job postings."""

    def __init__(
        self,
        jobs: JobRepository,
        portfolio: PortfolioRepository,
        applications: ApplicationRepository,
        notes: JobNoteRepository,
    ) -> None:
        self._jobs = jobs
        self._portfolio = portfolio
        self._applications = applications
        self._notes = notes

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

    def set_favorite(self, job_id: JobId, favorite: bool) -> Job:
        job = self._jobs.set_favorite(job_id, favorite)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return self._with_application(job)

    def discard(self, job_id: JobId) -> Job:
        return self._set_discarded(job_id, datetime.now(UTC))

    def restore(self, job_id: JobId) -> Job:
        return self._set_discarded(job_id, None)

    def _set_discarded(self, job_id: JobId, discarded_at: datetime | None) -> Job:
        job = self._jobs.set_discarded(job_id, discarded_at)
        if job is None:
            raise JobNotFoundError(f"job {job_id} not found")
        return self._with_application(job)

    def add_note(self, job_id: JobId, body: str) -> JobNote:
        self._require_job(job_id)
        return self._notes.add(JobNoteDraft(job_id=job_id, body=body))

    def list_notes(self, job_id: JobId) -> tuple[JobNote, ...]:
        self._require_job(job_id)
        return self._notes.list_by_job(job_id)

    def delete_note(self, note_id: JobNoteId) -> None:
        if not self._notes.delete(note_id):
            raise JobNoteNotFoundError(f"job note {note_id} not found")

    def _require_job(self, job_id: JobId) -> None:
        if self._jobs.get(job_id) is None:
            raise JobNotFoundError(f"job {job_id} not found")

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
        return replace(
            filters,
            levels=_inherit(filters.levels, filters.level, rules.levels),
            areas=_inherit(filters.areas, filters.area, rules.areas),
            locations=_inherit(filters.locations, filters.location, rules.locations),
            remote_only=_inherit_remote_only(filters, rules),
        )
