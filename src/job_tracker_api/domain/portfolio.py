"""Portfolio domain types: the canonical professional profile document.

The portfolio is a singleton JSONB document mirroring career-hub content
shapes (localized experience bullets with resolved skills, categorized skill
groups, projects with repo/demo/featured/topics). See
``docs/adr/0010-job-tracker-domain.md`` for the design rationale.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.jobs import JobArea, JobLevel
from job_tracker_api.domain.validation import (
    DomainValidationError,
    LocalizedText,
    PortfolioId,
    as_enum_tuple,
    clean_optional_text,
    clean_text,
)

NAME_MAX_LENGTH = 200
USERNAME_MAX_LENGTH = 100
AVATAR_URL_MAX_LENGTH = 2000
LINK_URL_MAX_LENGTH = 2000
LINK_LABEL_MAX_LENGTH = 100
COMPANY_MAX_LENGTH = 200
SLUG_MAX_LENGTH = 200
TITLE_MAX_LENGTH = 200
URL_MAX_LENGTH = 2000
REPO_MAX_LENGTH = 200
TOPIC_MAX_LENGTH = 80
ITEM_MAX_LENGTH = 100
MAX_BULLETS_PER_ENTRY = 50
MAX_EXPERIENCE_ENTRIES = 100
MAX_SKILL_GROUPS = 50
MAX_ITEMS_PER_GROUP = 100
MAX_PROJECTS = 200
MAX_LINKS = 20
MAX_FILTER_LOCATIONS = 50
MAX_FILTER_LOCATION_LENGTH = 200

MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class SkillCategory(StrEnum):
    """Career-hub skill categories."""

    FRONTEND = "frontend"
    BACKEND = "backend"
    DATABASES = "databases"
    DISTRIBUTED = "distributed"
    CLOUD = "cloud"
    TESTING = "testing"


class PortfolioLinkKind(StrEnum):
    GITHUB = "github"
    LINKEDIN = "linkedin"
    WEBSITE = "website"
    EMAIL = "email"
    OTHER = "other"


def _as_str_map(value: object) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise DomainValidationError("expected a locale->text mapping")
    return {str(key): str(item) for key, item in value.items()}


def _as_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise DomainValidationError("expected an object")
    return value


def _as_str_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value)


def _as_opt_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise DomainValidationError("expected an integer")
    if isinstance(value, int):
        return value
    return int(str(value))


def _validate_month(value: str, *, field_name: str) -> str:
    cleaned = clean_text(value, field=field_name, max_length=7)
    if not MONTH_PATTERN.match(cleaned):
        raise DomainValidationError(f"{field_name} must be YYYY-MM")
    return cleaned


def _clean_items(items: tuple[str, ...], *, field_name: str, max_length: int) -> tuple[str, ...]:
    return tuple(clean_text(item, field=field_name, max_length=max_length) for item in items)


def _localized_list(value: object) -> tuple[LocalizedText, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(
        LocalizedText.from_dict(_as_str_map(item)) for item in value if isinstance(item, Mapping)
    )


def _mapping_list(value: object) -> tuple[Mapping[str, object], ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, Mapping))


@dataclass(frozen=True, slots=True)
class PortfolioLink:
    """A single external link on the portfolio profile."""

    kind: PortfolioLinkKind
    url: str
    label: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, PortfolioLinkKind):
            object.__setattr__(self, "kind", PortfolioLinkKind(self.kind))
        object.__setattr__(
            self, "url", clean_text(self.url, field="link url", max_length=LINK_URL_MAX_LENGTH)
        )
        object.__setattr__(
            self,
            "label",
            clean_optional_text(self.label, field="link label", max_length=LINK_LABEL_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {"kind": self.kind.value, "url": self.url, "label": self.label}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioLink:
        raw_label = data.get("label")
        return cls(
            kind=PortfolioLinkKind(str(data["kind"])),
            url=str(data["url"]),
            label=str(raw_label) if raw_label is not None else None,
        )


@dataclass(frozen=True, slots=True)
class PortfolioBasics:
    """Profile header: name, headline, links."""

    full_name: str
    headline: LocalizedText
    subtitle: LocalizedText
    username: str
    location: LocalizedText
    avatar_url: str | None = None
    links: tuple[PortfolioLink, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "full_name",
            clean_text(self.full_name, field="full_name", max_length=NAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "username",
            clean_text(self.username, field="username", max_length=USERNAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "avatar_url",
            clean_optional_text(
                self.avatar_url, field="avatar_url", max_length=AVATAR_URL_MAX_LENGTH
            ),
        )
        if len(self.links) > MAX_LINKS:
            raise DomainValidationError(f"links must have at most {MAX_LINKS} items")
        object.__setattr__(self, "links", tuple(self.links))

    def to_dict(self) -> dict[str, object]:
        return {
            "full_name": self.full_name,
            "headline": self.headline.to_dict(),
            "subtitle": self.subtitle.to_dict(),
            "username": self.username,
            "location": self.location.to_dict(),
            "avatar_url": self.avatar_url,
            "links": [link.to_dict() for link in self.links],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioBasics:
        return cls(
            full_name=str(data["full_name"]),
            headline=LocalizedText.from_dict(_as_str_map(data["headline"])),
            subtitle=LocalizedText.from_dict(_as_str_map(data["subtitle"])),
            username=str(data["username"]),
            location=LocalizedText.from_dict(_as_str_map(data["location"])),
            avatar_url=(str(data["avatar_url"]) if data.get("avatar_url") is not None else None),
            links=tuple(PortfolioLink.from_dict(item) for item in _mapping_list(data.get("links"))),
        )


@dataclass(frozen=True, slots=True)
class ExperienceBullet:
    """One bullet of work experience with resolved skill tags."""

    text: LocalizedText
    skills: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "skills",
            _clean_items(self.skills, field_name="skill", max_length=ITEM_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {"text": self.text.to_dict(), "skills": list(self.skills)}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ExperienceBullet:
        return cls(
            text=LocalizedText.from_dict(_as_str_map(data["text"])),
            skills=_as_str_list(data.get("skills")),
        )


@dataclass(frozen=True, slots=True)
class ExperienceEntry:
    """A work-experience entry (company + role + localized bullets)."""

    company: str
    role: LocalizedText
    location: LocalizedText | None
    start: str
    end: str | None
    bullets: tuple[ExperienceBullet, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "company",
            clean_text(self.company, field="company", max_length=COMPANY_MAX_LENGTH),
        )
        object.__setattr__(self, "start", _validate_month(self.start, field_name="start"))
        if self.end is not None:
            object.__setattr__(self, "end", _validate_month(self.end, field_name="end"))
            if self.start > self.end:
                raise DomainValidationError("start must not be after end")
        if len(self.bullets) > MAX_BULLETS_PER_ENTRY:
            raise DomainValidationError(f"bullets must have at most {MAX_BULLETS_PER_ENTRY} items")
        object.__setattr__(self, "bullets", tuple(self.bullets))

    def to_dict(self) -> dict[str, object]:
        return {
            "company": self.company,
            "role": self.role.to_dict(),
            "location": self.location.to_dict() if self.location is not None else None,
            "start": self.start,
            "end": self.end,
            "bullets": [bullet.to_dict() for bullet in self.bullets],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ExperienceEntry:
        raw_location = data.get("location")
        return cls(
            company=str(data["company"]),
            role=LocalizedText.from_dict(_as_str_map(data["role"])),
            location=(
                LocalizedText.from_dict(_as_str_map(raw_location))
                if isinstance(raw_location, Mapping)
                else None
            ),
            start=str(data["start"]),
            end=str(data["end"]) if data.get("end") is not None else None,
            bullets=tuple(
                ExperienceBullet.from_dict(item) for item in _mapping_list(data.get("bullets"))
            ),
        )


@dataclass(frozen=True, slots=True)
class SkillGroup:
    """A category of skills (e.g. frontend: [React, TypeScript])."""

    category: SkillCategory
    items: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.category, SkillCategory):
            object.__setattr__(self, "category", SkillCategory(self.category))
        if len(self.items) > MAX_ITEMS_PER_GROUP:
            raise DomainValidationError(f"items must have at most {MAX_ITEMS_PER_GROUP} per group")
        object.__setattr__(
            self,
            "items",
            _clean_items(self.items, field_name="skill", max_length=ITEM_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {"category": self.category.value, "items": list(self.items)}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SkillGroup:
        return cls(
            category=SkillCategory(str(data["category"])),
            items=_as_str_list(data.get("items")),
        )


@dataclass(frozen=True, slots=True)
class ProjectEntry:
    """A portfolio project mirroring career-hub project frontmatter."""

    slug: str
    title: str
    summary: LocalizedText
    highlights: tuple[LocalizedText, ...] = ()
    repo_url: str | None = None
    demo_url: str | None = None
    featured: bool = False
    technologies: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    category: str | None = None
    stars: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "slug", clean_text(self.slug, field="slug", max_length=SLUG_MAX_LENGTH)
        )
        object.__setattr__(
            self, "title", clean_text(self.title, field="title", max_length=TITLE_MAX_LENGTH)
        )
        object.__setattr__(
            self,
            "repo_url",
            clean_optional_text(self.repo_url, field="repo_url", max_length=REPO_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "demo_url",
            clean_optional_text(self.demo_url, field="demo_url", max_length=URL_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "category",
            clean_optional_text(self.category, field="category", max_length=TOPIC_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "technologies",
            _clean_items(self.technologies, field_name="technology", max_length=ITEM_MAX_LENGTH),
        )
        if len(self.topics) > MAX_ITEMS_PER_GROUP:
            raise DomainValidationError(f"topics must have at most {MAX_ITEMS_PER_GROUP} items")
        object.__setattr__(
            self,
            "topics",
            _clean_items(self.topics, field_name="topic", max_length=TOPIC_MAX_LENGTH),
        )
        if self.stars is not None and self.stars < 0:
            raise DomainValidationError("stars must be non-negative")

    def to_dict(self) -> dict[str, object]:
        return {
            "slug": self.slug,
            "title": self.title,
            "summary": self.summary.to_dict(),
            "highlights": [highlight.to_dict() for highlight in self.highlights],
            "repo_url": self.repo_url,
            "demo_url": self.demo_url,
            "featured": self.featured,
            "technologies": list(self.technologies),
            "topics": list(self.topics),
            "category": self.category,
            "stars": self.stars,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ProjectEntry:
        return cls(
            slug=str(data["slug"]),
            title=str(data["title"]),
            summary=LocalizedText.from_dict(_as_str_map(data["summary"])),
            highlights=_localized_list(data.get("highlights")),
            repo_url=str(data["repo_url"]) if data.get("repo_url") is not None else None,
            demo_url=str(data["demo_url"]) if data.get("demo_url") is not None else None,
            featured=bool(data.get("featured", False)),
            technologies=_as_str_list(data.get("technologies")),
            topics=_as_str_list(data.get("topics")),
            category=str(data["category"]) if data.get("category") is not None else None,
            stars=_as_opt_int(data.get("stars")),
        )


@dataclass(frozen=True, slots=True)
class PortfolioFilters:
    """Stored default filter rules for job matching."""

    levels: tuple[JobLevel, ...] = ()
    areas: tuple[JobArea, ...] = ()
    locations: tuple[str, ...] = ()
    remote_only: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "levels", as_enum_tuple(self.levels, JobLevel))
        object.__setattr__(self, "areas", as_enum_tuple(self.areas, JobArea))
        if len(self.locations) > MAX_FILTER_LOCATIONS:
            raise DomainValidationError(f"locations must have at most {MAX_FILTER_LOCATIONS} items")
        object.__setattr__(
            self,
            "locations",
            _clean_items(
                self.locations,
                field_name="location",
                max_length=MAX_FILTER_LOCATION_LENGTH,
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "levels": [level.value for level in self.levels],
            "areas": [area.value for area in self.areas],
            "locations": list(self.locations),
            "remote_only": self.remote_only,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioFilters:
        return cls(
            levels=tuple(JobLevel(str(item)) for item in _as_str_list(data.get("levels"))),
            areas=tuple(JobArea(str(item)) for item in _as_str_list(data.get("areas"))),
            locations=_as_str_list(data.get("locations")),
            remote_only=bool(data.get("remote_only", False)),
        )


@dataclass(frozen=True, slots=True)
class PortfolioContent:
    """The JSONB document: everything except row identity/timestamps."""

    basics: PortfolioBasics
    experience: tuple[ExperienceEntry, ...] = ()
    skill_groups: tuple[SkillGroup, ...] = ()
    projects: tuple[ProjectEntry, ...] = ()
    filters: PortfolioFilters = field(default_factory=PortfolioFilters)

    def __post_init__(self) -> None:
        if len(self.experience) > MAX_EXPERIENCE_ENTRIES:
            raise DomainValidationError(
                f"experience must have at most {MAX_EXPERIENCE_ENTRIES} entries"
            )
        if len(self.skill_groups) > MAX_SKILL_GROUPS:
            raise DomainValidationError(f"skill_groups must have at most {MAX_SKILL_GROUPS} groups")
        if len(self.projects) > MAX_PROJECTS:
            raise DomainValidationError(f"projects must have at most {MAX_PROJECTS} entries")

    def to_dict(self) -> dict[str, object]:
        return {
            "basics": self.basics.to_dict(),
            "experience": [entry.to_dict() for entry in self.experience],
            "skill_groups": [group.to_dict() for group in self.skill_groups],
            "projects": [project.to_dict() for project in self.projects],
            "filters": self.filters.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioContent:
        return cls(
            basics=PortfolioBasics.from_dict(_as_mapping(data["basics"])),
            experience=tuple(
                ExperienceEntry.from_dict(item) for item in _mapping_list(data.get("experience"))
            ),
            skill_groups=tuple(
                SkillGroup.from_dict(item) for item in _mapping_list(data.get("skill_groups"))
            ),
            projects=tuple(
                ProjectEntry.from_dict(item) for item in _mapping_list(data.get("projects"))
            ),
            filters=PortfolioFilters.from_dict(_as_mapping(data.get("filters", {}))),
        )


@dataclass(frozen=True, slots=True)
class Portfolio:
    """Persisted singleton portfolio entity."""

    id: PortfolioId
    basics: PortfolioBasics
    experience: tuple[ExperienceEntry, ...]
    skill_groups: tuple[SkillGroup, ...]
    projects: tuple[ProjectEntry, ...]
    filters: PortfolioFilters
    created_at: datetime
    updated_at: datetime

    def content(self) -> PortfolioContent:
        """Re-wrap the document fields for repository upserts."""
        return PortfolioContent(
            basics=self.basics,
            experience=self.experience,
            skill_groups=self.skill_groups,
            projects=self.projects,
            filters=self.filters,
        )


class PortfolioRepository(Protocol):
    """Persistence contract for the singleton portfolio."""

    def get(self) -> Portfolio | None:
        """Return the singleton portfolio, or None before first upsert."""
        ...

    def upsert(self, content: PortfolioContent) -> Portfolio:
        """Insert or replace the singleton document; return the stored portfolio."""
        ...
