"""Job request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, iso_datetime, str_enum
from job_tracker_api.domain.jobs import (
    JobArea,
    JobFilterResult,
    JobLevel,
    JobSource,
    RequirementClassification,
)


class RequirementSchema(ApiModel):
    text: str
    classification: Annotated[
        RequirementClassification,
        BeforeValidator(str_enum(RequirementClassification)),
    ]
    weight: int = Field(default=5, ge=1, le=10)


class JobCreate(ApiModel):
    source: Annotated[JobSource, BeforeValidator(str_enum(JobSource))]
    url: str
    title: str
    company: str
    location: str
    area: Annotated[JobArea, BeforeValidator(str_enum(JobArea))]
    level: Annotated[JobLevel, BeforeValidator(str_enum(JobLevel))]
    external_id: str | None = None
    contract_type: str | None = None
    description: str = ""
    remote: bool = False
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    currency: str = "BRL"
    posted_at: Annotated[datetime | None, BeforeValidator(iso_datetime)] = None
    match_score: int | None = Field(default=None, ge=0, le=100)
    requirements: list[RequirementSchema] = Field(default_factory=list)
    filter_result: Annotated[JobFilterResult, BeforeValidator(str_enum(JobFilterResult))] = (
        JobFilterResult.UNEVALUATED
    )


class JobPatch(ApiModel):
    title: str | None = None
    company: str | None = None
    location: str | None = None
    area: Annotated[JobArea | None, BeforeValidator(str_enum(JobArea))] = None
    level: Annotated[JobLevel | None, BeforeValidator(str_enum(JobLevel))] = None
    contract_type: str | None = None
    description: str | None = None
    remote: bool | None = None
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    currency: str | None = None
    posted_at: Annotated[datetime | None, BeforeValidator(iso_datetime)] = None
    match_score: int | None = Field(default=None, ge=0, le=100)
    requirements: list[RequirementSchema] | None = None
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
    filter_result: JobFilterResult
    created_at: datetime
    salary_min: int | None
    salary_max: int | None
    currency: str
    match_score: int | None
    posted_at: datetime | None
    last_seen_at: datetime | None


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
    avg_match_score: float | None
