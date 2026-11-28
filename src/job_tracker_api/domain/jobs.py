"""Job posting domain: entity, filters, stats, and repository protocol.

Public surface is re-exported here so ``domain.jobs`` import paths stay
stable; primitives live in ``job_types.py`` and write documents in
``job_documents.py``. See ``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.applications import ApplicationStatus
from job_tracker_api.domain.job_documents import (
    JobDraft,
    JobPatch,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    AREA_MAX_LENGTH,
    COMPANY_MAX_LENGTH,
    CONTRACT_TYPE_MAX_LENGTH,
    DEFAULT_REQUIREMENT_WEIGHT,
    DESCRIPTION_MAX_LENGTH,
    EXTERNAL_ID_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    MAX_AGE_DAYS,
    MAX_SALARY_VALUE,
    REQUIREMENT_TEXT_MAX_LENGTH,
    REQUIREMENT_WEIGHT_MAX,
    REQUIREMENT_WEIGHT_MIN,
    REQUIREMENTS_MAX_COUNT,
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    JobArea,
    JobFilterResult,
    JobLevel,
    JobSortOrder,
    JobSource,
    _as_enum,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    as_enum_tuple,
    clean_optional_text,
    clean_tags,
    clean_text,
)

__all__ = [
    "AREA_MAX_LENGTH",
    "COMPANY_MAX_LENGTH",
    "CONTRACT_TYPE_MAX_LENGTH",
    "DEFAULT_REQUIREMENT_WEIGHT",
    "DESCRIPTION_MAX_LENGTH",
    "EXTERNAL_ID_MAX_LENGTH",
    "LOCATION_MAX_LENGTH",
    "MAX_AGE_DAYS",
    "MAX_SALARY_VALUE",
    "REQUIREMENTS_MAX_COUNT",
    "REQUIREMENT_TEXT_MAX_LENGTH",
    "REQUIREMENT_WEIGHT_MAX",
    "REQUIREMENT_WEIGHT_MIN",
    "TITLE_MAX_LENGTH",
    "URL_MAX_LENGTH",
    "Job",
    "JobArea",
    "JobDraft",
    "JobFilter",
    "JobFilterResult",
    "JobLevel",
    "JobPatch",
    "JobRepository",
    "JobSortOrder",
    "JobSource",
    "JobStats",
    "Requirement",
    "RequirementClassification",
]


@dataclass(frozen=True, slots=True)
class Job:
    """Persisted job posting entity."""

    id: JobId
    source: JobSource
    url: str
    title: str
    company: str
    location: str
    area: JobArea
    level: JobLevel
    external_id: str | None
    contract_type: str | None
    description: str
    remote: bool
    salary_min: int | None
    salary_max: int | None
    currency: str
    posted_at: datetime | None
    last_seen_at: datetime | None
    closed_at: datetime | None
    requirements: tuple[Requirement, ...]
    filter_result: JobFilterResult
    tags: tuple[str, ...]
    created_at: datetime
    # Read-model enrichment populated by JobService when a tracking
    # application exists; repositories always leave these None.
    application_id: ApplicationId | None = None
    application_status: ApplicationStatus | None = None


@dataclass(frozen=True, slots=True)
class JobFilter:
    """Query filters for listing jobs.

    ``None``/empty means "no constraint". ``level``/``area``/``location`` are
    singular constraints (query params); ``levels``/``areas``/``locations``
    are whitelists merged in by the service for ``preset=profile``.
    """

    source: JobSource | None = None
    level: JobLevel | None = None
    levels: tuple[JobLevel, ...] = ()
    area: JobArea | None = None
    areas: tuple[JobArea, ...] = ()
    location: str | None = None
    locations: tuple[str, ...] = ()
    remote_only: bool | None = None
    max_age_days: int | None = None
    tag: str | None = None
    sort: JobSortOrder = JobSortOrder.POSTED_DESC

    def __post_init__(self) -> None:
        object.__setattr__(self, "source", _as_enum(self.source, JobSource))
        object.__setattr__(self, "level", _as_enum(self.level, JobLevel))
        object.__setattr__(self, "area", _as_enum(self.area, JobArea))
        object.__setattr__(self, "sort", _as_enum(self.sort, JobSortOrder))
        object.__setattr__(self, "levels", as_enum_tuple(self.levels, JobLevel))
        object.__setattr__(self, "areas", as_enum_tuple(self.areas, JobArea))
        object.__setattr__(
            self,
            "location",
            clean_optional_text(self.location, field="location", max_length=LOCATION_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "locations",
            tuple(
                clean_text(loc, field="location", max_length=LOCATION_MAX_LENGTH)
                for loc in self.locations
            ),
        )
        if self.tag is not None:
            tags = clean_tags((self.tag,))
            object.__setattr__(self, "tag", tags[0] if tags else None)
        if self.max_age_days is not None and not 1 <= self.max_age_days <= MAX_AGE_DAYS:
            raise DomainValidationError(f"max_age_days must be between 1 and {MAX_AGE_DAYS}")


@dataclass(frozen=True, slots=True)
class JobStats:
    """Aggregated statistics for the dashboard."""

    total: int
    by_source: dict[str, int]
    by_level: dict[str, int]
    by_area: dict[str, int]
    filtered: dict[str, int]
    applications_by_status: dict[str, int]
    jobs_by_age: dict[str, int]


class JobRepository(Protocol):
    """Persistence contract used by the job service."""

    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        """Return jobs matching filters, newest first by posted_at."""
        ...

    def get(self, job_id: JobId) -> Job | None:
        """Return a single job by id, or None."""
        ...

    def get_many(self, job_ids: tuple[JobId, ...]) -> dict[JobId, Job]:
        """Return jobs keyed by id for the given ids (batch lookup)."""
        ...

    def add(self, draft: JobDraft) -> Job:
        """Persist a validated draft and return the stored job."""
        ...

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        """Apply a partial update and return the updated job, or None."""
        ...

    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        """Return an existing job conflicting on url or (source, external_id)."""
        ...

    def upsert_seen(self, draft: JobDraft, *, seen_at: datetime) -> tuple[Job, bool]:
        """Insert or refresh an ingested job; returns ``(job, created)``.

        On dedup hit the mutable fields are overwritten from ``draft``,
        ``last_seen_at`` is stamped with ``seen_at``, and ``closed_at``
        is cleared — a reappearing posting reopens.
        """
        ...

    def close_unseen(
        self,
        *,
        source: JobSource,
        closed_at: datetime,
        refreshed_ids: tuple[JobId, ...],
        seen_urls: tuple[str, ...],
        seen_external_ids: tuple[str, ...],
    ) -> int:
        """Mark jobs absent from a complete source enumeration as closed.

        Only call after a fetcher that declares ``full_enumeration``
        returned successfully. A job is closed when it was previously
        seen by ingestion (``last_seen_at`` set — manual jobs are never
        closed), is not already closed, was not refreshed in this run
        (``refreshed_ids``), and matches no fetched item's ``url`` or
        ``(source, external_id)`` — the last clause keeps postings that
        failed draft validation from being wrongly closed. Returns the
        number of jobs marked.
        """
        ...

    def stats(self) -> JobStats:
        """Return aggregated statistics for the dashboard."""
        ...
