"""Portfolio document request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import ApiModel, str_enum
from job_tracker_api.domain.jobs import JobArea, JobLevel
from job_tracker_api.domain.portfolio import PortfolioLinkKind, SkillCategory

LocalizedTextSchema = dict[str, str]


class PortfolioLinkSchema(ApiModel):
    kind: Annotated[PortfolioLinkKind, BeforeValidator(str_enum(PortfolioLinkKind))]
    url: str
    label: str | None = None


class PortfolioBasicsSchema(ApiModel):
    full_name: str
    headline: LocalizedTextSchema
    subtitle: LocalizedTextSchema
    username: str
    location: LocalizedTextSchema
    avatar_url: str | None = None
    links: list[PortfolioLinkSchema] = Field(default_factory=list)


class ExperienceBulletSchema(ApiModel):
    text: LocalizedTextSchema
    skills: list[str] = Field(default_factory=list)


class ExperienceEntrySchema(ApiModel):
    company: str
    role: LocalizedTextSchema
    location: LocalizedTextSchema | None = None
    start: str
    end: str | None = None
    bullets: list[ExperienceBulletSchema] = Field(default_factory=list)


class SkillGroupSchema(ApiModel):
    category: Annotated[SkillCategory, BeforeValidator(str_enum(SkillCategory))]
    items: list[str] = Field(default_factory=list)


class ProjectEntrySchema(ApiModel):
    slug: str
    title: str
    summary: LocalizedTextSchema
    highlights: list[LocalizedTextSchema] = Field(default_factory=list)
    repo_url: str | None = None
    demo_url: str | None = None
    featured: bool = False
    technologies: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    category: str | None = None
    stars: int | None = Field(default=None, ge=0)


class PortfolioFiltersSchema(ApiModel):
    levels: list[Annotated[JobLevel, BeforeValidator(str_enum(JobLevel))]] = Field(
        default_factory=list
    )
    areas: list[Annotated[JobArea, BeforeValidator(str_enum(JobArea))]] = Field(
        default_factory=list
    )
    locations: list[str] = Field(default_factory=list)
    remote_only: bool = False


class PortfolioDocument(ApiModel):
    """PUT /api/portfolio body: the full JSONB document."""

    basics: PortfolioBasicsSchema
    experience: list[ExperienceEntrySchema] = Field(default_factory=list)
    skill_groups: list[SkillGroupSchema] = Field(default_factory=list)
    projects: list[ProjectEntrySchema] = Field(default_factory=list)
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
