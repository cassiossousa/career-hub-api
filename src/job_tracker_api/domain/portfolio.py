"""Portfolio domain aggregate: document, filters, entity, repository protocol.

The singleton portfolio holds shared, locale-independent ``filters`` plus a
``documents`` map of one :class:`PortfolioContent` per locale. Leaf content
types live in ``portfolio_content.py`` and are re-exported here so
``domain.portfolio`` import paths stay stable. See
``.agents/context/0010-job-tracker-domain.md`` and
``.agents/context/0012-single-locale-documents.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.portfolio_content import (
    COMPANY_MAX_LENGTH,
    ITEM_MAX_LENGTH,
    LINK_LABEL_MAX_LENGTH,
    LINK_URL_MAX_LENGTH,
    MAX_BULLETS_PER_ENTRY,
    MAX_ITEMS_PER_GROUP,
    MAX_LINKS,
    NAME_MAX_LENGTH,
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
    SkillGroup,
    _as_str_list,
    _clean_items,
    _text_tuple,
)
from job_tracker_api.domain.portfolio_filters import (
    MAX_FILTER_LOCATION_LENGTH,
    MAX_FILTER_LOCATIONS,
    PortfolioFilters,
)
from job_tracker_api.domain.portfolio_languages import (
    MAX_PORTFOLIO_LANGUAGES,
    LanguageLabels,
    LanguageName,
    LanguageProficiency,
    PortfolioLanguage,
)
from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    PortfolioId,
    as_mapping,
    as_opt_int,
    clean_locale,
    clean_optional_text,
    clean_text,
    entries_from,
)

SLUG_MAX_LENGTH = 200
TITLE_MAX_LENGTH = 200
URL_MAX_LENGTH = 2000
REPO_MAX_LENGTH = 200
TOPIC_MAX_LENGTH = 80
MAX_EXPERIENCE_ENTRIES = 100
MAX_SKILL_GROUPS = 50
MAX_PROJECTS = 200

__all__ = [
    "COMPANY_MAX_LENGTH",
    "ITEM_MAX_LENGTH",
    "LINK_LABEL_MAX_LENGTH",
    "LINK_URL_MAX_LENGTH",
    "MAX_BULLETS_PER_ENTRY",
    "MAX_EXPERIENCE_ENTRIES",
    "MAX_FILTER_LOCATIONS",
    "MAX_FILTER_LOCATION_LENGTH",
    "MAX_ITEMS_PER_GROUP",
    "MAX_LINKS",
    "MAX_PORTFOLIO_LANGUAGES",
    "MAX_PROJECTS",
    "MAX_SKILL_GROUPS",
    "NAME_MAX_LENGTH",
    "REPO_MAX_LENGTH",
    "SLUG_MAX_LENGTH",
    "TITLE_MAX_LENGTH",
    "TOPIC_MAX_LENGTH",
    "URL_MAX_LENGTH",
    "ExperienceBullet",
    "ExperienceEntry",
    "LanguageLabels",
    "LanguageName",
    "LanguageProficiency",
    "Portfolio",
    "PortfolioBasics",
    "PortfolioContent",
    "PortfolioFilters",
    "PortfolioLanguage",
    "PortfolioLink",
    "PortfolioLinkKind",
    "PortfolioRepository",
    "ProjectEntry",
    "SkillGroup",
    "documents_from",
]


@dataclass(frozen=True, slots=True)
class ProjectEntry:
    """A portfolio project mirroring career-hub project frontmatter."""

    slug: str
    title: str
    summary: str
    highlights: tuple[str, ...] = ()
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
            "summary",
            clean_text(self.summary, field="summary", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "highlights",
            _clean_items(self.highlights, field_name="highlight", max_length=TEXT_MAX_LENGTH),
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
            "summary": self.summary,
            "highlights": list(self.highlights),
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
            summary=str(data["summary"]),
            highlights=_text_tuple(data.get("highlights")),
            repo_url=str(data["repo_url"]) if data.get("repo_url") is not None else None,
            demo_url=str(data["demo_url"]) if data.get("demo_url") is not None else None,
            featured=bool(data.get("featured", False)),
            technologies=_as_str_list(data.get("technologies")),
            topics=_as_str_list(data.get("topics")),
            category=str(data["category"]) if data.get("category") is not None else None,
            stars=as_opt_int(data.get("stars")),
        )


@dataclass(frozen=True, slots=True)
class PortfolioContent:
    """One locale's portfolio document: everything except identity/timestamps."""

    basics: PortfolioBasics
    summary: str = ""
    experience: tuple[ExperienceEntry, ...] = ()
    skill_groups: tuple[SkillGroup, ...] = ()
    projects: tuple[ProjectEntry, ...] = ()
    languages: tuple[PortfolioLanguage, ...] = ()

    def __post_init__(self) -> None:
        if len(self.experience) > MAX_EXPERIENCE_ENTRIES:
            raise DomainValidationError(
                f"experience must have at most {MAX_EXPERIENCE_ENTRIES} entries"
            )
        if len(self.skill_groups) > MAX_SKILL_GROUPS:
            raise DomainValidationError(f"skill_groups must have at most {MAX_SKILL_GROUPS} groups")
        if len(self.projects) > MAX_PROJECTS:
            raise DomainValidationError(f"projects must have at most {MAX_PROJECTS} entries")
        if len(self.languages) > MAX_PORTFOLIO_LANGUAGES:
            raise DomainValidationError(
                f"languages must have at most {MAX_PORTFOLIO_LANGUAGES} entries"
            )
        summary = clean_optional_text(self.summary, field="summary", max_length=TEXT_MAX_LENGTH)
        object.__setattr__(self, "summary", summary or "")

    def to_dict(self) -> dict[str, object]:
        return {
            "basics": self.basics.to_dict(),
            "summary": self.summary,
            "experience": [entry.to_dict() for entry in self.experience],
            "skill_groups": [group.to_dict() for group in self.skill_groups],
            "projects": [project.to_dict() for project in self.projects],
            "languages": [language.to_dict() for language in self.languages],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioContent:
        return cls(
            basics=PortfolioBasics.from_dict(as_mapping(data["basics"])),
            summary=str(data.get("summary") or ""),
            experience=entries_from(data.get("experience"), ExperienceEntry.from_dict),
            skill_groups=entries_from(data.get("skill_groups"), SkillGroup.from_dict),
            projects=entries_from(data.get("projects"), ProjectEntry.from_dict),
            languages=entries_from(data.get("languages"), PortfolioLanguage.from_dict),
        )


def documents_from(value: object) -> dict[str, PortfolioContent]:
    """Narrow the stored ``documents`` map to locale -> PortfolioContent."""
    mapping = as_mapping(value)
    documents: dict[str, PortfolioContent] = {}
    for raw_locale, raw_doc in mapping.items():
        locale = clean_locale(str(raw_locale))
        documents[locale] = PortfolioContent.from_dict(as_mapping(raw_doc))
    return documents


@dataclass(frozen=True, slots=True)
class Portfolio:
    """Persisted singleton portfolio: shared filters + per-locale documents."""

    id: PortfolioId
    filters: PortfolioFilters
    documents: Mapping[str, PortfolioContent]
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if not self.documents:
            raise DomainValidationError("portfolio requires at least one locale document")
        for raw_locale in self.documents:
            clean_locale(str(raw_locale))


class PortfolioRepository(Protocol):
    """Persistence contract for the singleton portfolio."""

    def get(self) -> Portfolio | None:
        """Return the singleton portfolio, or None before first upsert."""
        ...

    def upsert(
        self, locale: str, content: PortfolioContent, filters: PortfolioFilters | None
    ) -> Portfolio:
        """Upsert one locale's document; ``filters=None`` preserves existing rules."""
        ...
