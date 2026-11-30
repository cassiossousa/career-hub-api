"""Ingestion pipeline domain types: runs, fetched items, fetcher protocol.

A *fetcher* is infrastructure-side HTTP+parsing; the domain only sees the
``IngestedJob`` dataclass it returns. Runs are recorded for auditability —
every trigger (API or worker) writes an ``ingestion_runs`` row with
fetched/inserted/updated/failed counts. See
``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.job_types import (
    CONTRACT_TYPE_MAX_LENGTH,
    URL_MAX_LENGTH,
    JobArea,
    JobLevel,
    JobSource,
    _validate_currency,
)
from job_tracker_api.domain.validation import (
    DomainValidationError,
    IngestionRunId,
    clean_optional_text,
    clean_tags,
    clean_text,
)

MAX_INGESTION_ERROR_LENGTH = 500
MAX_INGESTED_DESCRIPTION_LENGTH = 20_000


class IngestionRunStatus(StrEnum):
    """Terminal states of a synchronous ingestion run."""

    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class IngestionUnsupportedError(LookupError):
    """Raised by fetchers for sources with no deterministic public feed."""


class IngestionRunNotFoundError(LookupError):
    """Raised when a referenced ingestion run does not exist."""


@dataclass(frozen=True, slots=True)
class IngestedJob:
    """Raw scraped posting before JobDraft validation.

    ``area``/``level`` are optional — scrapers that cannot determine them
    leave ``None`` and the service applies ``JobArea.OTHER`` /
    ``JobLevel.UNKNOWN``. ``tags`` must already be lowercase slugs
    (``clean_tags`` rejects anything else); parsers slugify source labels.
    """

    url: str
    title: str
    company: str
    location: str
    external_id: str | None = None
    description: str = ""
    remote: bool = False
    posted_at: datetime | None = None
    area: JobArea | None = None
    level: JobLevel | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str | None = None
    contract_type: str | None = None
    source_score: float | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "url", clean_text(self.url, field="url", max_length=URL_MAX_LENGTH)
        )
        object.__setattr__(self, "title", clean_text(self.title, field="title", max_length=300))
        object.__setattr__(
            self,
            "company",
            clean_text(self.company, field="company", max_length=300),
        )
        object.__setattr__(
            self,
            "location",
            clean_text(self.location, field="location", max_length=300),
        )
        object.__setattr__(
            self,
            "external_id",
            clean_optional_text(self.external_id, field="external_id", max_length=200),
        )
        object.__setattr__(
            self,
            "description",
            clean_optional_text(
                self.description,
                field="description",
                max_length=MAX_INGESTED_DESCRIPTION_LENGTH,
            )
            or "",
        )
        object.__setattr__(self, "area", _as_area(self.area))
        object.__setattr__(self, "level", _as_level(self.level))
        if self.currency is not None:
            object.__setattr__(self, "currency", _validate_currency(self.currency))
        object.__setattr__(
            self,
            "contract_type",
            clean_optional_text(
                self.contract_type,
                field="contract_type",
                max_length=CONTRACT_TYPE_MAX_LENGTH,
            ),
        )
        if self.source_score is not None:
            if (
                isinstance(self.source_score, bool)
                or not isinstance(self.source_score, (int, float))
                or self.source_score != self.source_score
                or self.source_score in (float("inf"), float("-inf"))
                or self.source_score < 0
            ):
                raise DomainValidationError("source_score must be a non-negative finite number")
            object.__setattr__(self, "source_score", float(self.source_score))
        object.__setattr__(self, "tags", clean_tags(self.tags))
        for value, field_name in (
            (self.salary_min, "salary_min"),
            (self.salary_max, "salary_max"),
        ):
            if value is not None and (isinstance(value, bool) or value < 0):
                raise DomainValidationError(f"{field_name} must be a non-negative integer")
        if self.posted_at is not None and self.posted_at.tzinfo is None:
            raise DomainValidationError("posted_at must be timezone-aware")


def _as_area(value: JobArea | str | None) -> JobArea | None:
    if value is None or isinstance(value, JobArea):
        return value
    return JobArea(str(value))


def _as_level(value: JobLevel | str | None) -> JobLevel | None:
    if value is None or isinstance(value, JobLevel):
        return value
    return JobLevel(str(value))


@dataclass(frozen=True, slots=True)
class IngestionRunDraft:
    """Validated input for recording an ingestion run."""

    source: JobSource
    status: IngestionRunStatus
    fetched: int
    inserted: int
    updated: int
    failed: int
    error: str | None
    started_at: datetime
    finished_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.source, JobSource):
            object.__setattr__(self, "source", JobSource(self.source))
        if not isinstance(self.status, IngestionRunStatus):
            object.__setattr__(self, "status", IngestionRunStatus(self.status))
        counts = (self.fetched, self.inserted, self.updated, self.failed)
        if any(value < 0 for value in counts):
            raise DomainValidationError("run counts must be non-negative")
        object.__setattr__(
            self,
            "error",
            clean_optional_text(self.error, field="error", max_length=MAX_INGESTION_ERROR_LENGTH),
        )
        for value, field_name in (
            (self.started_at, "started_at"),
            (self.finished_at, "finished_at"),
        ):
            if value.tzinfo is None:
                raise DomainValidationError(f"{field_name} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class IngestionRun:
    """Persisted ingestion run record."""

    id: IngestionRunId
    source: JobSource
    status: IngestionRunStatus
    fetched: int
    inserted: int
    updated: int
    failed: int
    error: str | None
    started_at: datetime
    finished_at: datetime
    created_at: datetime


class IngestionRunRepository(Protocol):
    """Persistence contract for ingestion runs."""

    def add(self, draft: IngestionRunDraft) -> IngestionRun:
        """Persist a completed run record."""
        ...

    def get(self, run_id: IngestionRunId) -> IngestionRun | None:
        """Return a single run by id, or None."""
        ...

    def list_all(self, *, limit: int, offset: int) -> tuple[list[IngestionRun], int]:
        """Return runs newest-first with total count."""
        ...


class JobFetcher(Protocol):
    """Fetches raw postings for one source; implemented in infrastructure."""

    @property
    def source(self) -> JobSource:
        """The JobSource this fetcher covers."""
        ...

    @property
    def full_enumeration(self) -> bool:
        """True when ``fetch()`` returns every posting the source lists.

        Only full enumerations may drive closure detection: a job absent
        from a partial page window proves nothing. Fetchers that cap
        pages or query subsets must return False.
        """
        ...

    def fetch(self) -> tuple[IngestedJob, ...]:
        """Return scraped postings; raise IngestionUnsupportedError when unavailable."""
        ...
