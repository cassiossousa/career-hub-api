"""Portfolio document request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    JsonInt,
    str_enum,
)
from job_tracker_api.domain.jobs import JobArea, JobLevel
from job_tracker_api.domain.portfolio import (
    AVATAR_URL_MAX_LENGTH,
    COMPANY_MAX_LENGTH,
    ITEM_MAX_LENGTH,
    LINK_LABEL_MAX_LENGTH,
    LINK_URL_MAX_LENGTH,
    MAX_BULLETS_PER_ENTRY,
    MAX_EXPERIENCE_ENTRIES,
    MAX_FILTER_LOCATION_LENGTH,
    MAX_FILTER_LOCATIONS,
    MAX_ITEMS_PER_GROUP,
    MAX_LINKS,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    NAME_MAX_LENGTH,
    REPO_MAX_LENGTH,
    SLUG_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
    URL_MAX_LENGTH,
    USERNAME_MAX_LENGTH,
    PortfolioLinkKind,
    SkillCategory,
)
from job_tracker_api.domain.validation import LOCALIZED_TEXT_MAX_LENGTH

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"

# Mirrors domain LocalizedText invariants: >=1 locale, locale keys matching
# LOCALE_PATTERN, bounded non-empty values. Strip-level empties (" ") still
# fall through to the domain's 422 — JSON Schema cannot express "non-blank".
LocalizedTextSchema = Annotated[
    dict[str, Annotated[str, Field(max_length=LOCALIZED_TEXT_MAX_LENGTH)]],
    Field(
        min_length=1,
        json_schema_extra={
            "patternProperties": {
                r"^[a-z]{2}(-[A-Za-z]{2})?$": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": LOCALIZED_TEXT_MAX_LENGTH,
                }
            },
            "additionalProperties": False,
        },
    ),
]


class PortfolioLinkSchema(ApiModel):
    kind: Annotated[PortfolioLinkKind, BeforeValidator(str_enum(PortfolioLinkKind))]
    url: str = Field(min_length=1, max_length=LINK_URL_MAX_LENGTH)
    label: str | None = Field(default=None, max_length=LINK_LABEL_MAX_LENGTH)


class PortfolioBasicsSchema(ApiModel):
    full_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    headline: LocalizedTextSchema
    subtitle: LocalizedTextSchema
    username: str = Field(min_length=1, max_length=USERNAME_MAX_LENGTH)
    location: LocalizedTextSchema
    avatar_url: str | None = Field(default=None, max_length=AVATAR_URL_MAX_LENGTH)
    links: list[PortfolioLinkSchema] = Field(default_factory=list, max_length=MAX_LINKS)


class ExperienceBulletSchema(ApiModel):
    text: LocalizedTextSchema
    skills: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list
    )


class ExperienceEntrySchema(ApiModel):
    company: str = Field(min_length=1, max_length=COMPANY_MAX_LENGTH)
    role: LocalizedTextSchema
    location: LocalizedTextSchema | None = None
    start: str = Field(min_length=1, max_length=7, pattern=_MONTH)
    end: str | None = Field(default=None, min_length=1, max_length=7, pattern=_MONTH)
    bullets: list[ExperienceBulletSchema] = Field(
        default_factory=list, max_length=MAX_BULLETS_PER_ENTRY
    )


class SkillGroupSchema(ApiModel):
    category: Annotated[SkillCategory, BeforeValidator(str_enum(SkillCategory))]
    items: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list, max_length=MAX_ITEMS_PER_GROUP
    )


class ProjectEntrySchema(ApiModel):
    slug: str = Field(min_length=1, max_length=SLUG_MAX_LENGTH)
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    summary: LocalizedTextSchema
    highlights: list[LocalizedTextSchema] = Field(default_factory=list)
    repo_url: str | None = Field(default=None, max_length=REPO_MAX_LENGTH)
    demo_url: str | None = Field(default=None, max_length=URL_MAX_LENGTH)
    featured: bool = False
    technologies: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list
    )
    topics: list[Annotated[str, Field(min_length=1, max_length=TOPIC_MAX_LENGTH)]] = Field(
        default_factory=list, max_length=MAX_ITEMS_PER_GROUP
    )
    category: str | None = Field(default=None, max_length=TOPIC_MAX_LENGTH)
    stars: JsonInt | None = Field(default=None, ge=0)


class PortfolioFiltersSchema(ApiModel):
    levels: list[Annotated[JobLevel, BeforeValidator(str_enum(JobLevel))]] = Field(
        default_factory=list
    )
    areas: list[Annotated[JobArea, BeforeValidator(str_enum(JobArea))]] = Field(
        default_factory=list
    )
    locations: list[Annotated[str, Field(min_length=1, max_length=MAX_FILTER_LOCATION_LENGTH)]] = (
        Field(default_factory=list, max_length=MAX_FILTER_LOCATIONS)
    )
    remote_only: bool = False


class PortfolioDocument(ApiModel):
    """PUT /api/portfolio body: the full JSONB document."""

    basics: PortfolioBasicsSchema
    experience: list[ExperienceEntrySchema] = Field(
        default_factory=list, max_length=MAX_EXPERIENCE_ENTRIES
    )
    skill_groups: list[SkillGroupSchema] = Field(default_factory=list, max_length=MAX_SKILL_GROUPS)
    projects: list[ProjectEntrySchema] = Field(default_factory=list, max_length=MAX_PROJECTS)
    filters: PortfolioFiltersSchema = Field(default_factory=PortfolioFiltersSchema)


class PortfolioResponse(ApiModel):
    id: int
    basics: PortfolioBasicsSchema
    experience: list[ExperienceEntrySchema]
    skill_groups: list[SkillGroupSchema]
    projects: list[ProjectEntrySchema]
    filters: PortfolioFiltersSchema
    created_at: datetime
    updated_at: datetime
