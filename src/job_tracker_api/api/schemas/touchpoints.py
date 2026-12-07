"""Touchpoint request/response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    OptJsonInt,
    TagSlug,
    iso_date,
    iso_datetime,
    str_enum,
)
from job_tracker_api.domain.job_types import MAX_SALARY_VALUE
from job_tracker_api.domain.touchpoints import (
    TOUCHPOINT_COMPANY_MAX_LENGTH,
    TOUCHPOINT_NOTES_MAX_LENGTH,
    TOUCHPOINT_RESUME_REF_MAX_LENGTH,
    TOUCHPOINT_ROLE_MAX_LENGTH,
    TOUCHPOINT_TRANSCRIPT_MAX_LENGTH,
    ResumeKind,
    TouchpointChannel,
    TouchpointKind,
    TouchpointOutcome,
)
from job_tracker_api.domain.validation import ID_MAX, TAG_MAX_COUNT

_SALARY_FIELD = Field(default=None, ge=0, le=MAX_SALARY_VALUE)
_OPT_ID_FIELD = Field(default=None, ge=1, le=ID_MAX)
_KIND_FIELD = BeforeValidator(str_enum(TouchpointKind))
_CHANNEL_FIELD = BeforeValidator(str_enum(TouchpointChannel))
_OUTCOME_FIELD = BeforeValidator(str_enum(TouchpointOutcome))
_RESUME_KIND_FIELD = BeforeValidator(str_enum(ResumeKind))
_OCCURRED_AT_FIELD = BeforeValidator(iso_datetime)
_OCCURRED_ON_FIELD = BeforeValidator(iso_date)


class TouchpointCreate(ApiModel):
    occurred_on: Annotated[date, _OCCURRED_ON_FIELD]
    occurred_at: Annotated[datetime | None, _OCCURRED_AT_FIELD] = None
    kind: Annotated[TouchpointKind, _KIND_FIELD] = TouchpointKind.CONVERSATION
    channel: Annotated[TouchpointChannel | None, _CHANNEL_FIELD] = None
    outcome: Annotated[TouchpointOutcome | None, _OUTCOME_FIELD] = None
    contact_id: OptJsonInt = _OPT_ID_FIELD
    application_id: OptJsonInt = _OPT_ID_FIELD
    company: str | None = Field(default=None, max_length=TOUCHPOINT_COMPANY_MAX_LENGTH)
    role: str | None = Field(default=None, max_length=TOUCHPOINT_ROLE_MAX_LENGTH)
    salary_min: OptJsonInt = _SALARY_FIELD
    salary_max: OptJsonInt = _SALARY_FIELD
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    resume_kind: Annotated[ResumeKind | None, _RESUME_KIND_FIELD] = None
    resume_ref: str | None = Field(default=None, max_length=TOUCHPOINT_RESUME_REF_MAX_LENGTH)
    resume_id: OptJsonInt = _OPT_ID_FIELD
    notes: str | None = Field(default=None, max_length=TOUCHPOINT_NOTES_MAX_LENGTH)
    transcript: str | None = Field(default=None, max_length=TOUCHPOINT_TRANSCRIPT_MAX_LENGTH)
    tags: list[TagSlug] | None = Field(default=None, max_length=TAG_MAX_COUNT)


class TouchpointPatch(ApiModel):
    occurred_on: Annotated[date | None, _OCCURRED_ON_FIELD] = None
    occurred_at: Annotated[datetime | None, _OCCURRED_AT_FIELD] = None
    kind: Annotated[TouchpointKind | None, _KIND_FIELD] = None
    channel: Annotated[TouchpointChannel | None, _CHANNEL_FIELD] = None
    outcome: Annotated[TouchpointOutcome | None, _OUTCOME_FIELD] = None
    contact_id: OptJsonInt = _OPT_ID_FIELD
    application_id: OptJsonInt = _OPT_ID_FIELD
    company: str | None = Field(default=None, max_length=TOUCHPOINT_COMPANY_MAX_LENGTH)
    role: str | None = Field(default=None, max_length=TOUCHPOINT_ROLE_MAX_LENGTH)
    salary_min: OptJsonInt = _SALARY_FIELD
    salary_max: OptJsonInt = _SALARY_FIELD
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    resume_kind: Annotated[ResumeKind | None, _RESUME_KIND_FIELD] = None
    resume_ref: str | None = Field(default=None, max_length=TOUCHPOINT_RESUME_REF_MAX_LENGTH)
    resume_id: OptJsonInt = _OPT_ID_FIELD
    notes: str | None = Field(default=None, max_length=TOUCHPOINT_NOTES_MAX_LENGTH)
    transcript: str | None = Field(default=None, max_length=TOUCHPOINT_TRANSCRIPT_MAX_LENGTH)
    tags: list[TagSlug] | None = Field(default=None, max_length=TAG_MAX_COUNT)


class TouchpointResponse(ApiModel):
    id: int
    occurred_on: date
    occurred_at: datetime | None
    kind: TouchpointKind
    channel: TouchpointChannel | None
    outcome: TouchpointOutcome | None
    contact_id: int | None
    # TouchpointResponse intentionally mirrors the Touchpoint entity fields;
    # the API boundary forbids sharing the domain type.
    # pylint: disable=duplicate-code
    application_id: int | None
    company: str | None
    role: str | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    resume_kind: ResumeKind | None
    resume_ref: str | None
    resume_id: int | None
    notes: str | None
    transcript: str | None
    tags: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


class TouchpointListResponse(ApiModel):
    touchpoints: list[TouchpointResponse]
    total: int
