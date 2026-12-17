"""Job request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    JsonInt,
    OptJsonInt,
    TagSlug,
    iso_datetime,
    str_enum,
)
from job_tracker_api.domain.applications import ApplicationStatus
from job_tracker_api.domain.job_notes import JOB_NOTE_BODY_MAX_LENGTH
from job_tracker_api.domain.jobs import (
    COMPANY_MAX_LENGTH,
    CONTRACT_TYPE_MAX_LENGTH,
    DESCRIPTION_MAX_LENGTH,
    EXTERNAL_ID_MAX_LENGTH,
    LOCATION_MAX_LENGTH,
    MAX_SALARY_VALUE,
    REQUIREMENT_TEXT_MAX_LENGTH,
    REQUIREMENTS_MAX_COUNT,
    TITLE_MAX_LENGTH,
    URL_MAX_LENGTH,
    JobArea,
    JobDraft,
    JobFilterResult,
    JobLevel,
    JobSource,
    Requirement,
    RequirementClassification,
    SalaryPeriod,
)
from job_tracker_api.domain.jobs import (
    JobPatch as DomainJobPatch,
)


class RequirementSchema(ApiModel):
    text: str = Field(min_length=1, max_length=REQUIREMENT_TEXT_MAX_LENGTH)
    classification: Annotated[
        RequirementClassification,
        BeforeValidator(str_enum(RequirementClassification)),
    ]
    weight: JsonInt = Field(default=5, ge=1, le=10)


class JobCreate(ApiModel):
    source: Annotated[JobSource, BeforeValidator(str_enum(JobSource))]
    url: str = Field(min_length=1, max_length=URL_MAX_LENGTH)
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    company: str = Field(min_length=1, max_length=COMPANY_MAX_LENGTH)
    location: str = Field(min_length=1, max_length=LOCATION_MAX_LENGTH)
    area: Annotated[JobArea, BeforeValidator(str_enum(JobArea))]
    level: Annotated[JobLevel, BeforeValidator(str_enum(JobLevel))]
    external_id: str | None = Field(default=None, max_length=EXTERNAL_ID_MAX_LENGTH)
    contract_type: str | None = Field(default=None, max_length=CONTRACT_TYPE_MAX_LENGTH)
    description: str = Field(default="", max_length=DESCRIPTION_MAX_LENGTH)
    remote: bool = False
    salary_min: OptJsonInt = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
    salary_max: OptJsonInt = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
    currency: str = Field(default="BRL", pattern="^[A-Za-z]{3}$")
    salary_period: Annotated[SalaryPeriod, BeforeValidator(str_enum(SalaryPeriod))] = (
        SalaryPeriod.UNKNOWN
    )
    posted_at: Annotated[datetime | None, BeforeValidator(iso_datetime)] = None
    requirements: list[RequirementSchema] = Field(
        default_factory=list, max_length=REQUIREMENTS_MAX_COUNT
    )
    tags: list[TagSlug] = Field(default_factory=list, max_length=20)
    filter_result: Annotated[JobFilterResult, BeforeValidator(str_enum(JobFilterResult))] = (
        JobFilterResult.UNEVALUATED
    )


class JobPatch(ApiModel):
    title: str | None = Field(default=None, min_length=1, max_length=TITLE_MAX_LENGTH)
    company: str | None = Field(default=None, min_length=1, max_length=COMPANY_MAX_LENGTH)
    location: str | None = Field(default=None, min_length=1, max_length=LOCATION_MAX_LENGTH)
    area: Annotated[JobArea | None, BeforeValidator(str_enum(JobArea))] = None
    level: Annotated[JobLevel | None, BeforeValidator(str_enum(JobLevel))] = None
    contract_type: str | None = Field(default=None, max_length=CONTRACT_TYPE_MAX_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)
    remote: bool | None = None
    salary_min: OptJsonInt = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
    salary_max: OptJsonInt = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
    currency: str | None = Field(default=None, pattern="^[A-Za-z]{3}$")
    salary_period: Annotated[SalaryPeriod | None, BeforeValidator(str_enum(SalaryPeriod))] = None
    posted_at: Annotated[datetime | None, BeforeValidator(iso_datetime)] = None
    requirements: list[RequirementSchema] | None = Field(
        default=None, max_length=REQUIREMENTS_MAX_COUNT
    )
    tags: list[TagSlug] | None = Field(default=None, max_length=20)
    filter_result: Annotated[JobFilterResult | None, BeforeValidator(str_enum(JobFilterResult))] = (
        None
    )


class JobResponse(ApiModel):
    id: int
    title: str
    company: str
    location: str
    remote: bool
    area: JobArea
    level: JobLevel
    source: JobSource
    url: str
    description: str
    contract_type: str | None
    external_id: str | None
    requirements: tuple[RequirementSchema, ...]
    tags: tuple[str, ...]
    filter_result: JobFilterResult
    created_at: datetime
    # JobResponse intentionally mirrors the Job entity fields; the API
    # boundary forbids sharing the domain type.
    # pylint: disable=duplicate-code
    salary_min: int | None
    salary_max: int | None
    currency: str
    salary_period: SalaryPeriod
    posted_at: datetime | None
    last_seen_at: datetime | None
    closed_at: datetime | None
    # Populated by JobService when a tracking application exists.
    application_id: int | None = None
    application_status: Annotated[
        ApplicationStatus | None, BeforeValidator(str_enum(ApplicationStatus))
    ] = None
    is_favorite: bool = False
    discarded_at: datetime | None = None


class JobNoteCreate(ApiModel):
    body: str = Field(min_length=1, max_length=JOB_NOTE_BODY_MAX_LENGTH)


class JobNoteResponse(ApiModel):
    id: int
    job_id: int
    body: str
    created_at: datetime


class JobNoteListResponse(ApiModel):
    notes: tuple[JobNoteResponse, ...]


class JobListResponse(ApiModel):
    jobs: list[JobResponse]
    total: int


class JobStatsResponse(ApiModel):
    total: int
    by_level: dict[str, int]
    by_source: dict[str, int]
    filtered: dict[str, int]
    by_area: dict[str, int]
    applications_by_status: dict[str, int]
    jobs_by_age: dict[str, int]


def _requirements_from_schema(items: list[RequirementSchema]) -> tuple[Requirement, ...]:
    return tuple(
        Requirement(
            text=item.text,
            classification=item.classification,
            weight=item.weight,
        )
        for item in items
    )


def job_create_to_draft(body: JobCreate) -> JobDraft:
    # model_dump serializes datetimes to "...Z" strings via the field_serializer;
    # pass the parsed objects through so the domain receives real types.
    data = body.model_dump(exclude={"requirements", "posted_at"})
    return JobDraft(
        requirements=_requirements_from_schema(body.requirements),
        posted_at=body.posted_at,
        **data,
    )


def job_patch_to_domain(body: JobPatch) -> DomainJobPatch:
    data = body.model_dump(exclude_unset=True, exclude={"requirements", "posted_at"})
    if "requirements" in body.model_fields_set:
        data["requirements"] = _requirements_from_schema(body.requirements or [])
    if "posted_at" in body.model_fields_set:
        data["posted_at"] = body.posted_at
    return DomainJobPatch(**data)
