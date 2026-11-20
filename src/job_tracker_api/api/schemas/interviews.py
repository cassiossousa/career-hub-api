"""Interview request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    iso_datetime,
    str_enum,
)
from job_tracker_api.domain.interviews import (
    INTERVIEW_DURATION_MAX_MINUTES,
    INTERVIEW_DURATION_MIN_MINUTES,
    INTERVIEW_LABEL_MAX_LENGTH,
    INTERVIEW_LOCATION_MAX_LENGTH,
    INTERVIEW_NOTES_MAX_LENGTH,
    InterviewMode,
    InterviewOutcome,
)

_DURATION_FIELD = Field(
    default=None,
    ge=INTERVIEW_DURATION_MIN_MINUTES,
    le=INTERVIEW_DURATION_MAX_MINUTES,
)


class InterviewCreate(ApiModel):
    scheduled_at: Annotated[datetime, BeforeValidator(iso_datetime)]
    duration_minutes: int | None = _DURATION_FIELD
    mode: Annotated[InterviewMode, BeforeValidator(str_enum(InterviewMode))] = InterviewMode.VIDEO
    outcome: Annotated[InterviewOutcome, BeforeValidator(str_enum(InterviewOutcome))] = (
        InterviewOutcome.PENDING
    )
    round_label: str | None = Field(default=None, max_length=INTERVIEW_LABEL_MAX_LENGTH)
    location: str | None = Field(default=None, max_length=INTERVIEW_LOCATION_MAX_LENGTH)
    notes: str | None = Field(default=None, max_length=INTERVIEW_NOTES_MAX_LENGTH)


class InterviewPatch(ApiModel):
    scheduled_at: Annotated[datetime | None, BeforeValidator(iso_datetime)] = None
    duration_minutes: int | None = _DURATION_FIELD
    mode: Annotated[InterviewMode | None, BeforeValidator(str_enum(InterviewMode))] = None
    outcome: Annotated[InterviewOutcome | None, BeforeValidator(str_enum(InterviewOutcome))] = None
    round_label: str | None = Field(default=None, max_length=INTERVIEW_LABEL_MAX_LENGTH)
    location: str | None = Field(default=None, max_length=INTERVIEW_LOCATION_MAX_LENGTH)
    notes: str | None = Field(default=None, max_length=INTERVIEW_NOTES_MAX_LENGTH)


class InterviewResponse(ApiModel):
    id: int
    application_id: int
    mode: InterviewMode
    outcome: InterviewOutcome
    scheduled_at: datetime
    duration_minutes: int | None
    round_label: str | None
    location: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class InterviewListResponse(ApiModel):
    interviews: list[InterviewResponse]
    total: int
