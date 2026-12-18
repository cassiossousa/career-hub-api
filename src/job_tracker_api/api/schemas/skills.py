"""Technical-skill catalog + derivation schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from job_tracker_api.api.schemas.common import ApiModel
from job_tracker_api.domain.skill_derivation import SkillEvidenceSource
from job_tracker_api.domain.skills import SKILL_NAME_MAX_LENGTH
from job_tracker_api.domain.validation import SKILL_GROUP_NAME_MAX_LENGTH

_GROUP_FIELD = Field(min_length=1, max_length=SKILL_GROUP_NAME_MAX_LENGTH)
_NAME_FIELD = Field(min_length=1, max_length=SKILL_NAME_MAX_LENGTH)


class SkillCreate(ApiModel):
    name: str = _NAME_FIELD
    group: str = _GROUP_FIELD
    labels: dict[str, str] = Field(default_factory=dict)


class SkillPatch(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=SKILL_NAME_MAX_LENGTH)
    group: str | None = Field(default=None, min_length=1, max_length=SKILL_GROUP_NAME_MAX_LENGTH)
    labels: dict[str, str] | None = None


class SkillResponse(ApiModel):
    id: int
    name: str
    group: str
    labels: dict[str, str]
    created_at: datetime
    updated_at: datetime


class SkillListResponse(ApiModel):
    skills: list[SkillResponse]
    total: int


class SkillGroupCreate(ApiModel):
    name: str = _GROUP_FIELD


class SkillGroupRename(ApiModel):
    name: str = _GROUP_FIELD


class SkillGroupResponse(ApiModel):
    name: str
    position: int
    skill_count: int
    created_at: datetime
    updated_at: datetime


class SkillGroupListResponse(ApiModel):
    groups: list[SkillGroupResponse]


class SkillGroupLabelsResponse(ApiModel):
    group: str
    labels: dict[str, str]


class SkillGroupLabelsListResponse(ApiModel):
    groups: list[SkillGroupLabelsResponse]


class SkillGroupLabelsUpdate(ApiModel):
    labels: dict[str, str] = Field(default_factory=dict)


class SkillEvidenceResponse(ApiModel):
    source: SkillEvidenceSource
    label: str
    text: str


class DerivedSkillResponse(ApiModel):
    name: str
    evidence: list[SkillEvidenceResponse]


class DerivedSkillGroupResponse(ApiModel):
    category: str
    items: list[DerivedSkillResponse]


class SkillsDerivationResponse(ApiModel):
    groups: list[DerivedSkillGroupResponse]
    # Deprecated: text-derived skills always evidence catalog hits, so there
    # is nothing unmatched. Kept required-but-empty for contract stability.
    unmatched: list[str] = Field(deprecated=True)
