"""Portfolio document request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BeforeValidator, Field

from job_tracker_api.api.schemas.common import (
    ApiModel,
    OptJsonInt,
    SkillGroupName,
    str_enum,
)
from job_tracker_api.api.schemas.github import GithubProjectSchema
from job_tracker_api.domain.jobs import JobArea, JobLevel
from job_tracker_api.domain.portfolio import (
    COMPANY_MAX_LENGTH,
    ITEM_MAX_LENGTH,
    LANGUAGE_LABEL_MAX_LENGTH,
    LINK_LABEL_MAX_LENGTH,
    LINK_URL_MAX_LENGTH,
    MAX_BULLETS_PER_ENTRY,
    MAX_EXPERIENCE_ENTRIES,
    MAX_FILTER_LOCATION_LENGTH,
    MAX_FILTER_LOCATIONS,
    MAX_ITEMS_PER_GROUP,
    MAX_LINKS,
    MAX_PORTFOLIO_LANGUAGES,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    NAME_MAX_LENGTH,
    PROFICIENCY_MAX_LENGTH,
    REPO_MAX_LENGTH,
    SLUG_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
    URL_MAX_LENGTH,
    LanguageName,
    PortfolioLinkKind,
)
from job_tracker_api.domain.validation import (
    LOCALE_MAX_LENGTH,
    LOCALE_PATTERN,
    TEXT_MAX_LENGTH,
)

_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"

# Mirrors domain clean_locale: bounded, LOCALE_PATTERN-shaped tag.
LocaleSchema = Annotated[
    str,
    Field(min_length=2, max_length=LOCALE_MAX_LENGTH, pattern=LOCALE_PATTERN.pattern),
]

# Mirrors domain clean_text bounds on document text fields. Strip-level
# empties (" ") still fall through to the domain's 422 — JSON Schema cannot
# express "non-blank".
TextSchema = Annotated[str, Field(min_length=1, max_length=TEXT_MAX_LENGTH)]


class PortfolioLinkSchema(ApiModel):
    kind: Annotated[PortfolioLinkKind, BeforeValidator(str_enum(PortfolioLinkKind))]
    url: str = Field(min_length=1, max_length=LINK_URL_MAX_LENGTH)
    label: str | None = Field(default=None, max_length=LINK_LABEL_MAX_LENGTH)


class PortfolioBasicsSchema(ApiModel):
    full_name: str = Field(min_length=1, max_length=NAME_MAX_LENGTH)
    headline: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    subtitle: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    location: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    pronouns: str | None = Field(default=None, max_length=TEXT_MAX_LENGTH)
    links: list[PortfolioLinkSchema] = Field(default_factory=list, max_length=MAX_LINKS)


class ExperienceBulletSchema(ApiModel):
    text: TextSchema
    skills: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list
    )


class ExperienceEntrySchema(ApiModel):
    company: str = Field(min_length=1, max_length=COMPANY_MAX_LENGTH)
    role: TextSchema
    location: TextSchema | None = None
    start: str = Field(min_length=1, max_length=7, pattern=_MONTH)
    end: str | None = Field(default=None, min_length=1, max_length=7, pattern=_MONTH)
    # None means "unset": the domain infers ``end is None`` so documents
    # written before the flag existed keep their "Present" rendering.
    present: bool | None = None
    bullets: list[ExperienceBulletSchema] = Field(
        default_factory=list, max_length=MAX_BULLETS_PER_ENTRY
    )


class SkillGroupSchema(ApiModel):
    category: SkillGroupName
    items: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list, max_length=MAX_ITEMS_PER_GROUP
    )


class ProjectEntrySchema(ApiModel):
    slug: str = Field(min_length=1, max_length=SLUG_MAX_LENGTH)
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    summary: TextSchema
    highlights: list[TextSchema] = Field(default_factory=list)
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
    stars: OptJsonInt = Field(default=None, ge=0)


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


class LanguageLabelsSchema(ApiModel):
    """Per-locale display overrides for one language entry's fields."""

    name: str | None = Field(default=None, max_length=LANGUAGE_LABEL_MAX_LENGTH)
    proficiency: str | None = Field(default=None, max_length=LANGUAGE_LABEL_MAX_LENGTH)


class PortfolioLanguageSchema(ApiModel):
    language: Annotated[LanguageName, BeforeValidator(str_enum(LanguageName))]
    proficiency: str = Field(min_length=1, max_length=PROFICIENCY_MAX_LENGTH)
    labels: dict[str, LanguageLabelsSchema] = Field(default_factory=dict)


class PortfolioContentSchema(ApiModel):
    """One locale's portfolio content (no locale tag, no shared filters)."""

    basics: PortfolioBasicsSchema
    summary: str = Field(default="", max_length=TEXT_MAX_LENGTH)
    summary_skills: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list, max_length=MAX_ITEMS_PER_GROUP
    )
    experience: list[ExperienceEntrySchema] = Field(
        default_factory=list, max_length=MAX_EXPERIENCE_ENTRIES
    )
    skill_groups: list[SkillGroupSchema] = Field(default_factory=list, max_length=MAX_SKILL_GROUPS)
    projects: list[ProjectEntrySchema] = Field(default_factory=list, max_length=MAX_PROJECTS)
    languages: list[PortfolioLanguageSchema] = Field(
        default_factory=list, max_length=MAX_PORTFOLIO_LANGUAGES
    )


class PortfolioDocument(PortfolioContentSchema):
    """PUT /api/portfolio body: one locale's document + optional shared filters.

    ``filters`` is entity-level, not per-locale: when present it replaces the
    portfolio's stored filter rules; when absent the existing rules are kept.
    """

    locale: LocaleSchema
    filters: PortfolioFiltersSchema | None = None


class PortfolioResponse(ApiModel):
    id: int
    filters: PortfolioFiltersSchema
    documents: dict[str, PortfolioContentSchema]
    created_at: datetime
    updated_at: datetime


class PortfolioLanguagePublicResponse(ApiModel):
    """Display-resolved language entry for the public read endpoint."""

    language: LanguageName
    proficiency: str
    name: str
    proficiency_label: str


class PortfolioLanguagesResponse(ApiModel):
    languages: list[PortfolioLanguagePublicResponse]


class PortfolioSiteDocumentSchema(ApiModel):
    """Public site document: ``PortfolioContent`` minus ``projects``.

    Projects are served by ``GET /api/github/projects`` (GitHub is their
    source of truth — ADR 0041), and ``languages`` is display-resolved
    per document locale instead of carrying raw labels.
    """

    basics: PortfolioBasicsSchema
    summary: str = Field(default="", max_length=TEXT_MAX_LENGTH)
    summary_skills: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list, max_length=MAX_ITEMS_PER_GROUP
    )
    experience: list[ExperienceEntrySchema] = Field(
        default_factory=list, max_length=MAX_EXPERIENCE_ENTRIES
    )
    skill_groups: list[SkillGroupSchema] = Field(default_factory=list, max_length=MAX_SKILL_GROUPS)
    languages: list[PortfolioLanguagePublicResponse] = Field(default_factory=list)


class PortfolioSiteResponse(ApiModel):
    """Site payload: per-locale documents plus GitHub-sourced projects.

    ``projects`` is keyed by locale — each entry is the localized
    ``GithubProject`` list for that locale, resolved from
    ``README.<locale>.md`` siblings with base-README fallback (ADR 0047).
    Empty when the GitHub feed is unavailable or unconfigured; the SPA
    falls back to its bundled snapshot on non-2xx, not on empty projects.
    """

    documents: dict[str, PortfolioSiteDocumentSchema]
    projects: dict[str, list[GithubProjectSchema]] = Field(default_factory=dict)
