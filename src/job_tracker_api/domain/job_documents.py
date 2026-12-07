"""Job write documents: drafts, patches, and requirement entries.

Input-side types validated before persistence; the read-side entity,
filters, stats, and repository protocol live in ``jobs.py``. See
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from job_tracker_api.domain.job_requirements import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    COMPANY_MAX_LENGTH,
    CONTRACT_TYPE_MAX_LENGTH,
    DESCRIPTION_MAX_LENGTH,
    EXTERNAL_ID_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    REQUIREMENTS_MAX_COUNT,
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    JobArea,
    JobFilterResult,
    JobLevel,
    JobSource,
    SalaryPeriod,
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

__all__ = [
    "JobDraft",
    "JobPatch",
    "Requirement",
    "RequirementClassification",
]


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
    salary_period: SalaryPeriod = SalaryPeriod.UNKNOWN
    posted_at: datetime | None = None
    requirements: tuple[Requirement, ...] = ()
    filter_result: JobFilterResult = JobFilterResult.UNEVALUATED
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _coerce_draft_enums(self)
        _clean_draft_text(self)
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


def _coerce_draft_enums(draft: JobDraft) -> None:
    object.__setattr__(draft, "source", _as_enum(draft.source, JobSource))
    object.__setattr__(draft, "area", _as_enum(draft.area, JobArea))
    object.__setattr__(draft, "level", _as_enum(draft.level, JobLevel))
    object.__setattr__(draft, "filter_result", _as_enum(draft.filter_result, JobFilterResult))
    object.__setattr__(
        draft, "salary_period", _as_enum(draft.salary_period, SalaryPeriod) or SalaryPeriod.UNKNOWN
    )


def _clean_draft_text(draft: JobDraft) -> None:
    object.__setattr__(draft, "url", clean_text(draft.url, field="url", max_length=URL_MAX_LENGTH))
    object.__setattr__(
        draft, "title", clean_text(draft.title, field="title", max_length=TITLE_MAX_LENGTH)
    )
    object.__setattr__(
        draft,
        "company",
        clean_text(draft.company, field="company", max_length=COMPANY_MAX_LENGTH),
    )
    object.__setattr__(
        draft,
        "location",
        clean_text(draft.location, field="location", max_length=LOCATION_MAX_LENGTH),
    )
    object.__setattr__(
        draft,
        "description",
        (
            clean_optional_text(
                draft.description, field="description", max_length=DESCRIPTION_MAX_LENGTH
            )
            or ""
        ),
    )
    object.__setattr__(
        draft,
        "external_id",
        clean_optional_text(
            draft.external_id, field="external_id", max_length=EXTERNAL_ID_MAX_LENGTH
        ),
    )
    object.__setattr__(
        draft,
        "contract_type",
        clean_optional_text(
            draft.contract_type, field="contract_type", max_length=CONTRACT_TYPE_MAX_LENGTH
        ),
    )


def _check_requirements_count(requirements: tuple[Requirement, ...]) -> None:
    if len(requirements) > REQUIREMENTS_MAX_COUNT:
        raise DomainValidationError(
            f"requirements must have at most {REQUIREMENTS_MAX_COUNT} items"
        )


def _clean_patch_required_text(patch: JobPatch) -> None:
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


def _clean_patch_optional_text(patch: JobPatch) -> None:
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


def _clean_patch_text(patch: JobPatch) -> None:
    _clean_patch_required_text(patch)
    _clean_patch_optional_text(patch)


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
    salary_period: SalaryPeriod | None = None
    posted_at: datetime | None = None
    requirements: tuple[Requirement, ...] | None = None
    filter_result: JobFilterResult | None = None
    tags: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "area", _as_enum(self.area, JobArea))
        object.__setattr__(self, "level", _as_enum(self.level, JobLevel))
        object.__setattr__(self, "filter_result", _as_enum(self.filter_result, JobFilterResult))
        object.__setattr__(self, "salary_period", _as_enum(self.salary_period, SalaryPeriod))
        _clean_patch_text(self)
        _validate_patch_compensation(self)
        _validate_patch_collections(self)


def _validate_patch_compensation(patch: JobPatch) -> None:
    if patch.salary_min is not None or patch.salary_max is not None:
        _validate_salary(patch.salary_min, patch.salary_max)
    if patch.currency is not None:
        object.__setattr__(patch, "currency", _validate_currency(patch.currency))
    if patch.posted_at is not None:
        object.__setattr__(
            patch,
            "posted_at",
            _require_aware_datetime(patch.posted_at, field="posted_at", reject_future=True),
        )


def _validate_patch_collections(patch: JobPatch) -> None:
    if patch.requirements is not None:
        _check_requirements_count(patch.requirements)
        object.__setattr__(patch, "requirements", tuple(patch.requirements))
    if patch.tags is not None:
        object.__setattr__(patch, "tags", clean_tags(patch.tags))
