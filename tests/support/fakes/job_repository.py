"""In-memory JobRepository; records list_filtered calls for assertions."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from job_tracker_api.domain.job_repository import SeenSnapshot
from job_tracker_api.domain.jobs import (
    Job,
    JobDiscardedFilter,
    JobDraft,
    JobFilter,
    JobPatch,
    JobSource,
    JobStats,
)
from job_tracker_api.domain.validation import JobId
from tests.support.fakes.builders import job as _job
from tests.support.fakes.patching import pick


def _still_listed(job: Job, source: JobSource, urls: set[str], ext_ids: set[str]) -> bool:
    return job.url in urls or (
        job.external_id is not None and job.source == source and job.external_id in ext_ids
    )


def _annotation_rows(rows: list[Job], filters: JobFilter) -> list[Job]:
    if filters.favorite_only:
        rows = [j for j in rows if j.is_favorite]
    if filters.discarded is JobDiscardedFilter.INCLUDE:
        return rows
    want_discarded = filters.discarded is JobDiscardedFilter.ONLY
    return [j for j in rows if (j.discarded_at is not None) == want_discarded]


def _closable(
    job: Job,
    source: JobSource,
    refreshed: set[JobId],
    still_listed: bool,
) -> bool:
    return (
        job.source == source
        and job.last_seen_at is not None
        and job.id not in refreshed
        and job.closed_at is None
        and not still_listed
    )


class FakeJobRepository:
    """In-memory JobRepository; records list_filtered calls for assertions."""

    def __init__(self, jobs: list[Job] | None = None) -> None:
        self.jobs = list(jobs or [])
        self.list_calls: list[JobFilter] = []
        self._next_id = 100

    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        self.list_calls.append(filters)
        rows = self.jobs
        if filters.tag is not None:
            rows = [j for j in rows if filters.tag in j.tags]
        rows = _annotation_rows(rows, filters)
        return rows[offset : offset + limit], len(rows)

    def get(self, job_id: JobId) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    def get_many(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Job]:
        wanted = set(job_ids)
        return {j.id: j for j in self.jobs if j.id in wanted}

    def add(self, draft: JobDraft) -> Job:
        self._next_id += 1
        job = replace(
            _job(self._next_id),
            source=draft.source,
            url=draft.url,
            title=draft.title,
            company=draft.company,
            location=draft.location,
            area=draft.area,
            level=draft.level,
            external_id=draft.external_id,
            contract_type=draft.contract_type,
            description=draft.description,
            remote=draft.remote,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            currency=draft.currency,
            salary_period=draft.salary_period,
            posted_at=draft.posted_at,
            requirements=draft.requirements,
            filter_result=draft.filter_result,
            tags=draft.tags,
        )
        self.jobs.append(job)
        return job

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        job = self.get(job_id)
        if job is None:
            return None
        updated = Job(
            id=job.id,
            source=job.source,
            url=job.url,
            title=pick(patch.title, job.title),
            company=pick(patch.company, job.company),
            location=pick(patch.location, job.location),
            area=pick(patch.area, job.area),
            level=pick(patch.level, job.level),
            external_id=job.external_id,
            contract_type=pick(patch.contract_type, job.contract_type),
            description=pick(patch.description, job.description),
            remote=pick(patch.remote, job.remote),
            salary_min=pick(patch.salary_min, job.salary_min),
            salary_max=pick(patch.salary_max, job.salary_max),
            currency=pick(patch.currency, job.currency),
            salary_period=pick(patch.salary_period, job.salary_period),
            posted_at=pick(patch.posted_at, job.posted_at),
            last_seen_at=job.last_seen_at,
            closed_at=job.closed_at,
            requirements=pick(patch.requirements, job.requirements),
            filter_result=pick(patch.filter_result, job.filter_result),
            tags=pick(patch.tags, job.tags),
            created_at=job.created_at,
            is_favorite=job.is_favorite,
            discarded_at=job.discarded_at,
        )
        self.jobs = [updated if j.id == job_id else j for j in self.jobs]
        return updated

    def set_favorite(self, job_id: JobId, favorite: bool) -> Job | None:
        job = self.get(job_id)
        if job is None:
            return None
        updated = replace(job, is_favorite=favorite)
        self.jobs = [updated if j.id == job_id else j for j in self.jobs]
        return updated

    def set_discarded(self, job_id: JobId, discarded_at: datetime | None) -> Job | None:
        job = self.get(job_id)
        if job is None:
            return None
        updated = replace(job, discarded_at=discarded_at)
        self.jobs = [updated if j.id == job_id else j for j in self.jobs]
        return updated

    def upsert_seen(self, draft: JobDraft, *, seen_at: datetime) -> tuple[Job, bool]:
        existing = self.find_by_dedup(
            source=draft.source, external_id=draft.external_id, url=draft.url
        )
        if existing is None:
            job = self.add(draft)
            updated = replace(job, last_seen_at=seen_at)
            self.jobs = [updated if j.id == job.id else j for j in self.jobs]
            return updated, True
        patch = JobPatch(
            title=draft.title,
            company=draft.company,
            location=draft.location,
            area=draft.area,
            level=draft.level,
            contract_type=draft.contract_type,
            description=draft.description,
            remote=draft.remote,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            currency=draft.currency,
            salary_period=draft.salary_period,
            posted_at=draft.posted_at,
            requirements=draft.requirements,
            filter_result=draft.filter_result,
            tags=draft.tags,
        )
        patched = self.update(existing.id, patch)
        assert patched is not None
        refreshed = replace(patched, last_seen_at=seen_at, closed_at=None)
        self.jobs = [refreshed if j.id == existing.id else j for j in self.jobs]
        return refreshed, False

    def close_unseen(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen: SeenSnapshot,
    ) -> int:
        urls = set(seen.seen_urls)
        ext_ids = set(seen.seen_external_ids)
        refreshed = set(seen.refreshed_ids)
        closed = 0
        updated_jobs: list[Job] = []
        for j in self.jobs:
            still_listed = _still_listed(j, source, urls, ext_ids)
            if _closable(j, source, refreshed, still_listed):
                updated_jobs.append(replace(j, closed_at=closed_at))
                closed += 1
            else:
                updated_jobs.append(j)
        self.jobs = updated_jobs
        return closed

    def close_stale(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        seen_before: datetime,
    ) -> int:
        closed = 0
        updated_jobs: list[Job] = []
        for j in self.jobs:
            stale = (
                j.source == source
                and j.last_seen_at is not None
                and j.last_seen_at < seen_before
                and j.closed_at is None
            )
            if stale:
                updated_jobs.append(replace(j, closed_at=closed_at))
                closed += 1
            else:
                updated_jobs.append(j)
        self.jobs = updated_jobs
        return closed

    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        for j in self.jobs:
            if j.url == url or (
                external_id is not None and j.source == source and j.external_id == external_id
            ):
                return j
        return None

    def stats(self) -> JobStats:
        return JobStats(
            total=len(self.jobs),
            by_source={},
            by_level={},
            by_area={},
            filtered={},
            applications_by_status={},
            jobs_by_age={},
        )

    def list_salary_candidates(self, *, max_age_days: int, limit: int) -> list[Job]:
        cutoff = datetime.now(UTC) - timedelta(days=max_age_days)
        rows = [
            j
            for j in self.jobs
            if j.salary_min is not None
            and j.salary_max is not None
            and j.posted_at is not None
            and j.posted_at >= cutoff
        ]
        rows.sort(key=lambda j: (j.posted_at or datetime.min.replace(tzinfo=UTC)), reverse=True)
        return rows[:limit]
