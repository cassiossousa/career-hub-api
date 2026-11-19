"""Job posting domain types, invariants, and repository protocol."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.validation import (
    DomainValidationError,
    JobId,
    as_enum_tuple,
    clean_optional_text,
    clean_text,
)

TITLE_MAX_LENGTH = 200
COMPANY_MAX_LENGTH = 200
LOCATION_MAX_LENGTH = 200
AREA_MAX_LENGTH = 80
DESCRIPTION_MAX_LENGTH = 20000
URL_MAX_LENGTH = 2000
EXTERNAL_ID_MAX_LENGTH = 200
CONTRACT_TYPE_MAX_LENGTH = 80
REQUIREMENTS_MAX_COUNT = 100
REQUIREMENT_TEXT_MAX_LENGTH = 500
MATCH_SCORE_MIN = 0
MATCH_SCORE_MAX = 100
REQUIREMENT_WEIGHT_MIN = 1
REQUIREMENT_WEIGHT_MAX = 10
DEFAULT_REQUIREMENT_WEIGHT = 5


class JobSource(StrEnum):
    GUPY = "gupy"
    SOLIDES = "solides"
    EMPREGOS_COM_BR = "empregos_com_br"
    SINE_BAHIA = "sine_bahia"
    CASA_DO_TRABALHADOR = "casa_do_trabalhador"
    REMOTE = "remote"
    GOOGLE_JOBS = "google_jobs"
    MANUAL = "manual"
    OTHER = "other"


class JobLevel(StrEnum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"


class JobArea(StrEnum):
    FRONTEND = "frontend"
    BACKEND = "backend"
    FULLSTACK = "fullstack"
    DATA = "data"
    DEVOPS = "devops"
    MOBILE = "mobile"
    QA = "qa"
    MANAGEMENT = "management"
    OTHER = "other"


class JobSortOrder(StrEnum):
    POSTED_DESC = "posted_desc"
    MATCH_SCORE_DESC = "match_score_desc"
    MATCH_SCORE_ASC = "match_score_asc"


class JobFilterResult(StrEnum):
    UNEVALUATED = "unevaluated"
    PASSED = "passed"
    FILTERED_LEVEL = "filtered_level"
    FILTERED_LOCATION = "filtered_location"
    FILTERED_AREA = "filtered_area"
    FILTERED_REMOTE = "filtered_remote"
    FILTERED_AGE = "filtered_age"


class RequirementClassification(StrEnum):
    """Wilson's 4-tier adherence classification."""

    PROVEN = "proven"
    EQUIVALENT = "equivalent"
    PARTIAL = "partial"
    UNPROVEN = "unproven"


# Salary columns are sa.Integer (Postgres int4); values above this overflow
# at the DB layer. Domain rejects them first so the API returns 422, not 500.
MAX_SALARY_VALUE = 2_147_483_647


def _require_aware_datetime(
    value: datetime | None, *, field: str, reject_future: bool = False
) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise DomainValidationError(f"{field} must be timezone-aware")
    if reject_future and value is not None and value > datetime.now(UTC):
        raise DomainValidationError(f"{field} must not be in the future")
    return value


def _validate_salary(min_value: int | None, max_value: int | None) -> None:
    if min_value is not None and min_value < 0:
        raise DomainValidationError("salary_min must be non-negative")
    if max_value is not None and max_value < 0:
        raise DomainValidationError("salary_max must be non-negative")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise DomainValidationError("salary_min must not exceed salary_max")
    for label, value in (("salary_min", min_value), ("salary_max", max_value)):
        if value is not None and value > MAX_SALARY_VALUE:
            raise DomainValidationError(f"{label} must not exceed {MAX_SALARY_VALUE}")


def _validate_match_score(value: int | None) -> None:
    if value is not None and not MATCH_SCORE_MIN <= value <= MATCH_SCORE_MAX:
        raise DomainValidationError(
            f"match_score must be between {MATCH_SCORE_MIN} and {MATCH_SCORE_MAX}"
        )


def _as_enum[EnumT: StrEnum](value: EnumT | None, enum_cls: type[EnumT]) -> EnumT | None:
    """Coerce a raw value to the enum; members and None pass through."""
    if value is None or isinstance(value, enum_cls):
        return value
    return enum_cls(str(value))


def _validate_currency(value: str) -> str:
    cleaned = clean_text(value, field="currency", max_length=3)
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise DomainValidationError("currency must be a 3-letter code")
    return cleaned.upper()


@dataclass(frozen=True, slots=True)
class Requirement:
    """A single job requirement with classification and weight."""

    text: str
    classification: RequirementClassification
    weight: int = DEFAULT_REQUIREMENT_WEIGHT

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "text",
            clean_text(self.text, field="requirement text", max_length=REQUIREMENT_TEXT_MAX_LENGTH),
        )
        if not isinstance(self.classification, RequirementClassification):
            object.__setattr__(
                self, "classification", RequirementClassification(self.classification)
            )
        if not REQUIREMENT_WEIGHT_MIN <= self.weight <= REQUIREMENT_WEIGHT_MAX:
            raise DomainValidationError(
                f"requirement weight must be between "
                f"{REQUIREMENT_WEIGHT_MIN} and {REQUIREMENT_WEIGHT_MAX}"
            )


@dataclass(frozen=True, slots=True)
class JobDraft:
    """Validated input for creating a job posting."""

    source: JobSource
    url: str
    title: str
    company: str
    location: str
    area: JobArea
    level: JobLevel
    external_id: str | None = None
    contract_type: str | None = None
    description: str = ""
    remote: bool = False
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str = "BRL"
    posted_at: datetime | None = None
    match_score: int | None = None
    requirements: tuple[Requirement, ...] = ()
    filter_result: JobFilterResult = JobFilterResult.UNEVALUATED

    def __post_init__(self) -> None:
        if not isinstance(self.source, JobSource):
            object.__setattr__(self, "source", JobSource(self.source))
        if not isinstance(self.area, JobArea):
            object.__setattr__(self, "area", JobArea(self.area))
        if not isinstance(self.level, JobLevel):
            object.__setattr__(self, "level", JobLevel(self.level))
        if not isinstance(self.filter_result, JobFilterResult):
            object.__setattr__(self, "filter_result", JobFilterResult(self.filter_result))
        object.__setattr__(
            self, "url", clean_text(self.url, field="url", max_length=URL_MAX_LENGTH)
        )
        object.__setattr__(
            self, "title", clean_text(self.title, field="title", max_length=TITLE_MAX_LENGTH)
        )
        object.__setattr__(
            self,
            "company",
            clean_text(self.company, field="company", max_length=COMPANY_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "location",
            clean_text(self.location, field="location", max_length=LOCATION_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "description",
            (
                clean_text(self.description, field="description", max_length=DESCRIPTION_MAX_LENGTH)
                if self.description.strip()
                else ""
            ),
        )
        object.__setattr__(
            self,
            "external_id",
            clean_optional_text(
                self.external_id, field="external_id", max_length=EXTERNAL_ID_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "contract_type",
            clean_optional_text(
                self.contract_type, field="contract_type", max_length=CONTRACT_TYPE_MAX_LENGTH
            ),
        )
        _validate_salary(self.salary_min, self.salary_max)
        object.__setattr__(self, "currency", _validate_currency(self.currency))
        object.__setattr__(
            self,
            "posted_at",
            _require_aware_datetime(self.posted_at, field="posted_at", reject_future=True),
        )
        _validate_match_score(self.match_score)
        _check_requirements_count(self.requirements)
        object.__setattr__(self, "requirements", tuple(self.requirements))


def _check_requirements_count(requirements: tuple[Requirement, ...]) -> None:
    if len(requirements) > REQUIREMENTS_MAX_COUNT:
        raise DomainValidationError(
            f"requirements must have at most {REQUIREMENTS_MAX_COUNT} items"
        )


def _clean_patch_text(patch: JobPatch) -> None:
    if patch.title is not None:
        object.__setattr__(
            patch, "title", clean_text(patch.title, field="title", max_length=TITLE_MAX_LENGTH)
        )
    if patch.company is not None:
        object.__setattr__(
            patch,
            "company",
            clean_text(patch.company, field="company", max_length=COMPANY_MAX_LENGTH),
        )
    if patch.location is not None:
        object.__setattr__(
            patch,
            "location",
            clean_text(patch.location, field="location", max_length=LOCATION_MAX_LENGTH),
        )
    if patch.description is not None:
        object.__setattr__(
            patch,
            "description",
            (
                clean_text(
                    patch.description, field="description", max_length=DESCRIPTION_MAX_LENGTH
                )
                if patch.description.strip()
                else ""
            ),
        )
    if patch.contract_type is not None:
        object.__setattr__(
            patch,
            "contract_type",
            clean_optional_text(
                patch.contract_type,
                field="contract_type",
                max_length=CONTRACT_TYPE_MAX_LENGTH,
            ),
        )


@dataclass(frozen=True, slots=True)
class JobPatch:
    """Partial update for a job posting. ``None`` means "leave unchanged"."""

    title: str | None = None
    company: str | None = None
    location: str | None = None
    area: JobArea | None = None
    level: JobLevel | None = None
    contract_type: str | None = None
    description: str | None = None
    remote: bool | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str | None = None
    posted_at: datetime | None = None
    match_score: int | None = None
    requirements: tuple[Requirement, ...] | None = None
    filter_result: JobFilterResult | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "area", _as_enum(self.area, JobArea))
        object.__setattr__(self, "level", _as_enum(self.level, JobLevel))
        object.__setattr__(self, "filter_result", _as_enum(self.filter_result, JobFilterResult))
        _clean_patch_text(self)
        if self.salary_min is not None or self.salary_max is not None:
            _validate_salary(self.salary_min, self.salary_max)
        if self.currency is not None:
            object.__setattr__(self, "currency", _validate_currency(self.currency))
        if self.posted_at is not None:
            object.__setattr__(
                self,
                "posted_at",
                _require_aware_datetime(self.posted_at, field="posted_at", reject_future=True),
            )
        _validate_match_score(self.match_score)
        if self.requirements is not None:
            _check_requirements_count(self.requirements)
            object.__setattr__(self, "requirements", tuple(self.requirements))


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
    match_score: int | None
    requirements: tuple[Requirement, ...]
    filter_result: JobFilterResult
    created_at: datetime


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
    min_match_score: int | None = None
    max_age_days: int | None = None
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
        if self.min_match_score is not None:
            _validate_match_score(self.min_match_score)
        if self.max_age_days is not None and self.max_age_days < 1:
            raise DomainValidationError("max_age_days must be at least 1")


@dataclass(frozen=True, slots=True)
class JobStats:
    """Aggregated statistics for the dashboard."""

    total: int
    by_source: dict[str, int]
    by_level: dict[str, int]
    by_area: dict[str, int]
    filtered: dict[str, int]
    applications_by_status: dict[str, int]
    avg_match_score: float | None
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

    def add(self, draft: JobDraft) -> Job:
        """Persist a validated draft and return the stored job."""
        ...

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        """Apply a partial update and return the updated job, or None."""
        ...

    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        """Return an existing job conflicting on url or (source, external_id)."""
        ...

    def stats(self) -> JobStats:
        """Return aggregated statistics for the dashboard."""
        ...
