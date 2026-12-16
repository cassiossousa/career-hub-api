"""Profile-fact request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
)
from job_tracker_api.domain.validation import TEXT_MAX_LENGTH

_VALUE_FIELD = Field(max_length=TEXT_MAX_LENGTH)

FactCategoryField = Annotated[FactCategory, BeforeValidator(str_enum(FactCategory))]
FactSensitivityField = Annotated[FactSensitivity, BeforeValidator(str_enum(FactSensitivity))]


class ProfileFactUpsert(ApiModel):
    category: FactCategoryField
    value: str = _VALUE_FIELD
    sensitivity: FactSensitivityField = FactSensitivity.NORMAL


class ProfileFactResponse(ApiModel):
    key: str
    category: FactCategoryField
    value: str
    sensitivity: FactSensitivityField
    created_at: datetime
    updated_at: datetime


class ProfileFactListResponse(ApiModel):
    facts: list[ProfileFactResponse]
    total: int
