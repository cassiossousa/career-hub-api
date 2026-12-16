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
from typing import Protocol

from job_tracker_api.domain.ingestion_runs import (
    MAX_INGESTION_ERROR_LENGTH,
    IngestionRun,
    IngestionRunDraft,
    IngestionRunNotFoundError,
    IngestionRunRepository,
    IngestionRunStatus,
)
from job_tracker_api.domain.job_types import (
    CONTRACT_TYPE_MAX_LENGTH,
    EMPHASIS_TERM_MAX_LENGTH,
    EMPHASIS_TERMS_MAX_COUNT,
    URL_MAX_LENGTH,
    JobArea,
    JobLevel,
    JobSource,
    SalaryPeriod,
    _validate_currency,
)
from job_tracker_api.domain.validation import (
    DomainValidationError,
    clean_optional_text,
    clean_tags,
    clean_text,
)

__all__ = [
    "MAX_INGESTED_DESCRIPTION_LENGTH",
    "MAX_INGESTION_ERROR_LENGTH",
    "IngestedJob",
    "IngestionRun",
    "IngestionRunDraft",
    "IngestionRunNotFoundError",
    "IngestionRunRepository",
    "IngestionRunStatus",
    "IngestionUnsupportedError",
    "JobFetcher",
]

MAX_INGESTED_DESCRIPTION_LENGTH = 20_000


class IngestionUnsupportedError(LookupError):
    """Raised by fetchers for sources with no deterministic public feed."""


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
    salary_period: SalaryPeriod | None = None
    contract_type: str | None = None
    source_score: float | None = None
    tags: tuple[str, ...] = ()
    # Bold/emphasized phrases recovered from the source markup before
    # html_to_text flattened it; merged into requirements at ingest.
    emphasized: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _clean_text_fields(self)
        object.__setattr__(self, "area", _as_area(self.area))
        object.__setattr__(self, "level", _as_level(self.level))
        object.__setattr__(self, "salary_period", _as_salary_period(self.salary_period))
        if self.currency is not None:
            object.__setattr__(self, "currency", _validate_currency(self.currency))
        object.__setattr__(self, "source_score", _clean_source_score(self.source_score))
        object.__setattr__(self, "tags", clean_tags(self.tags))
        object.__setattr__(self, "emphasized", _clean_emphasis(self.emphasized))
        _require_nonneg_int(self.salary_min, "salary_min")
        _require_nonneg_int(self.salary_max, "salary_max")
        if self.posted_at is not None and self.posted_at.tzinfo is None:
            raise DomainValidationError("posted_at must be timezone-aware")


def _clean_text_fields(job: IngestedJob) -> None:
    object.__setattr__(job, "url", clean_text(job.url, field="url", max_length=URL_MAX_LENGTH))
    object.__setattr__(job, "title", clean_text(job.title, field="title", max_length=300))
    object.__setattr__(job, "company", clean_text(job.company, field="company", max_length=300))
    object.__setattr__(job, "location", clean_text(job.location, field="location", max_length=300))
    object.__setattr__(
        job,
        "external_id",
        clean_optional_text(job.external_id, field="external_id", max_length=200),
    )
    object.__setattr__(
        job,
        "description",
        clean_optional_text(
            job.description,
            field="description",
            max_length=MAX_INGESTED_DESCRIPTION_LENGTH,
        )
        or "",
    )
    object.__setattr__(
        job,
        "contract_type",
        clean_optional_text(
            job.contract_type,
            field="contract_type",
            max_length=CONTRACT_TYPE_MAX_LENGTH,
        ),
    )


def _clean_emphasis(terms: tuple[str, ...]) -> tuple[str, ...]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for term in terms:
        stripped = term.strip()
        if not stripped or len(stripped) > EMPHASIS_TERM_MAX_LENGTH:
            continue
        text = clean_text(stripped, field="emphasized term", max_length=EMPHASIS_TERM_MAX_LENGTH)
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
        if len(cleaned) >= EMPHASIS_TERMS_MAX_COUNT:
            break
    return tuple(cleaned)


def _is_bad_score(value: float) -> bool:
    return (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value != value
        or value in (float("inf"), float("-inf"))
        or value < 0
    )


def _clean_source_score(value: float | None) -> float | None:
    if value is None:
        return None
    if _is_bad_score(value):
        raise DomainValidationError("source_score must be a non-negative finite number")
    return float(value)


def _require_nonneg_int(value: int | None, name: str) -> None:
    if value is not None and (isinstance(value, bool) or value < 0):
        raise DomainValidationError(f"{name} must be a non-negative integer")


def _as_area(value: JobArea | str | None) -> JobArea | None:
    if value is None or isinstance(value, JobArea):
        return value
    return JobArea(str(value))


def _as_level(value: JobLevel | str | None) -> JobLevel | None:
    if value is None or isinstance(value, JobLevel):
        return value
    return JobLevel(str(value))


def _as_salary_period(value: SalaryPeriod | str | None) -> SalaryPeriod | None:
    if value is None or isinstance(value, SalaryPeriod):
        return value
    return SalaryPeriod(str(value))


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
