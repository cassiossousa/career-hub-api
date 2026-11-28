"""Job write documents: drafts, patches, and requirement entries.

Input-side types validated before persistence; the read-side entity,
filters, stats, and repository protocol live in ``jobs.py``. See
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from job_tracker_api.domain.job_types import (
    COMPANY_MAX_LENGTH,
    CONTRACT_TYPE_MAX_LENGTH,
    DEFAULT_REQUIREMENT_WEIGHT,
    DESCRIPTION_MAX_LENGTH,
    EXTERNAL_ID_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    REQUIREMENT_TEXT_MAX_LENGTH,
    REQUIREMENT_WEIGHT_MAX,
    REQUIREMENT_WEIGHT_MIN,
    REQUIREMENTS_MAX_COUNT,
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    JobArea,
    JobFilterResult,
    JobLevel,
    JobSource,
    _as_enum,
    _require_aware_datetime,
    _validate_currency,
    _validate_salary,
)
from job_tracker_api.domain.validation import (
    DomainValidationError,
    clean_optional_text,
    clean_tags,
    clean_text,
)


class RequirementClassification(StrEnum):
    """Wilson's 4-tier adherence classification."""

    PROVEN = "proven"
    EQUIVALENT = "equivalent"
    PARTIAL = "partial"
    UNPROVEN = "unproven"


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
    area: JobArea
    level: JobLevel
    url: str
    title: str
    company: str
    location: str
    external_id: str | None = None
    contract_type: str | None = None
    description: str = ""
    remote: bool = False
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str = "BRL"
    posted_at: datetime | None = None
    requirements: tuple[Requirement, ...] = ()
    filter_result: JobFilterResult = JobFilterResult.UNEVALUATED
    tags: tuple[str, ...] = ()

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
                clean_optional_text(
                    self.description, field="description", max_length=DESCRIPTION_MAX_LENGTH
                )
                or ""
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
        _check_requirements_count(self.requirements)
        object.__setattr__(self, "requirements", tuple(self.requirements))
        object.__setattr__(self, "tags", clean_tags(self.tags))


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
                clean_optional_text(
                    patch.description, field="description", max_length=DESCRIPTION_MAX_LENGTH
                )
                or ""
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

    area: JobArea | None = None
    level: JobLevel | None = None
    title: str | None = None
    company: str | None = None
    location: str | None = None
    contract_type: str | None = None
    description: str | None = None
    remote: bool | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    currency: str | None = None
    posted_at: datetime | None = None
    requirements: tuple[Requirement, ...] | None = None
    filter_result: JobFilterResult | None = None
    tags: tuple[str, ...] | None = None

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
        if self.requirements is not None:
            _check_requirements_count(self.requirements)
            object.__setattr__(self, "requirements", tuple(self.requirements))
        if self.tags is not None:
            object.__setattr__(self, "tags", clean_tags(self.tags))
