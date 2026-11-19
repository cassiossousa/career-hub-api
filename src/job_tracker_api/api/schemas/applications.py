"""Application request/response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, JsonInt, iso_date, str_enum
from job_tracker_api.domain.applications import NOTES_MAX_LENGTH, ApplicationStatus
from job_tracker_api.domain.validation import BIGINT_MAX


class ApplicationCreate(ApiModel):
    job_id: JsonInt = Field(ge=1, le=BIGINT_MAX)
    status: Annotated[ApplicationStatus, BeforeValidator(str_enum(ApplicationStatus))] = (
        ApplicationStatus.SAVED
    )
    notes: str | None = Field(default=None, max_length=NOTES_MAX_LENGTH)
    applied_at: Annotated[date | None, BeforeValidator(iso_date)] = None


class ApplicationPatch(ApiModel):
    status: Annotated[ApplicationStatus | None, BeforeValidator(str_enum(ApplicationStatus))] = None
    notes: str | None = Field(default=None, max_length=NOTES_MAX_LENGTH)
    applied_at: Annotated[date | None, BeforeValidator(iso_date)] = None


class ApplicationResponse(ApiModel):
    id: int
    job_id: int
    portfolio_id: int
    status: ApplicationStatus
    notes: str | None
    applied_at: date | None
    status_changed_at: datetime
    created_at: datetime


class ApplicationListResponse(ApiModel):
    applications: list[ApplicationResponse]
    total: int
