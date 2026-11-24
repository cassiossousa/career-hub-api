"""Cover letter request/response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from job_tracker_api.api.schemas.common import ApiModel
from job_tracker_api.api.schemas.portfolio import LocaleSchema
from job_tracker_api.domain.cover_letters import (
    COVER_LETTER_BODY_MAX_LENGTH,
    COVER_LETTER_SUBJECT_MAX_LENGTH,
)


class CoverLetterUpsert(ApiModel):
    locale: LocaleSchema
    subject: str | None = Field(default=None, max_length=COVER_LETTER_SUBJECT_MAX_LENGTH)
    # Domain requires non-blank text; \S declares "contains a non-space char"
    # so schema-valid payloads don't 422 on whitespace-only bodies.
    body_text: str = Field(max_length=COVER_LETTER_BODY_MAX_LENGTH, pattern=r"\S")


class CoverLetterResponse(ApiModel):
    id: int
    application_id: int
    locale: str
    subject: str | None
    body_text: str
    created_at: datetime
    updated_at: datetime
