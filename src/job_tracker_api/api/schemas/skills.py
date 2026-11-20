"""Technical-skill catalog + derivation schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.skills import (
    SKILL_NAME_MAX_LENGTH,
    SkillEvidenceSource,
)

_GROUP_FIELD = Annotated[SkillCategory, BeforeValidator(str_enum(SkillCategory))]
_GROUP_OPTIONAL_FIELD = Annotated[SkillCategory | None, BeforeValidator(str_enum(SkillCategory))]
_NAME_FIELD = Field(min_length=1, max_length=SKILL_NAME_MAX_LENGTH)


class SkillCreate(ApiModel):
    name: str = _NAME_FIELD
    group: _GROUP_FIELD


class SkillPatch(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=SKILL_NAME_MAX_LENGTH)
    group: _GROUP_OPTIONAL_FIELD = None


class SkillResponse(ApiModel):
    id: int
    name: str
    group: SkillCategory
    created_at: datetime
    updated_at: datetime


class SkillListResponse(ApiModel):
    skills: list[SkillResponse]
    total: int


class SkillEvidenceResponse(ApiModel):
    source: SkillEvidenceSource
    label: str
    text: str


class DerivedSkillResponse(ApiModel):
    name: str
    evidence: list[SkillEvidenceResponse]


class DerivedSkillGroupResponse(ApiModel):
    category: SkillCategory
    items: list[DerivedSkillResponse]


class SkillsDerivationResponse(ApiModel):
    groups: list[DerivedSkillGroupResponse]
    unmatched: list[str]
