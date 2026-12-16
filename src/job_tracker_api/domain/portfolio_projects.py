"""Portfolio project leaf type: ``ProjectEntry`` and its bounds.

Split from ``portfolio.py`` to keep modules under the length cap; the
aggregate document, entity, filters, and repository protocol stay there.
See ``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from job_tracker_api.domain.portfolio_content import (
    ITEM_MAX_LENGTH,
    MAX_ITEMS_PER_GROUP,
    _as_str_list,
    _clean_items,
)
from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    as_opt_int,
    clean_optional_text,
    clean_text,
)

SLUG_MAX_LENGTH = 200
TITLE_MAX_LENGTH = 200
URL_MAX_LENGTH = 2000
REPO_MAX_LENGTH = 200
TOPIC_MAX_LENGTH = 80
MAX_EXPERIENCE_ENTRIES = 100
MAX_SKILL_GROUPS = 50
MAX_PROJECTS = 200


def _text_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    items = tuple(item for item in value if isinstance(item, str))
    return _clean_items(items, field_name="highlight", max_length=TEXT_MAX_LENGTH)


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
        _clean_project_text(self)
        _clean_project_collections(self)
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


def _clean_project_text(entry: ProjectEntry) -> None:
    object.__setattr__(
        entry, "slug", clean_text(entry.slug, field="slug", max_length=SLUG_MAX_LENGTH)
    )
    object.__setattr__(
        entry, "title", clean_text(entry.title, field="title", max_length=TITLE_MAX_LENGTH)
    )
    object.__setattr__(
        entry, "summary", clean_text(entry.summary, field="summary", max_length=TEXT_MAX_LENGTH)
    )
    object.__setattr__(
        entry,
        "repo_url",
        clean_optional_text(entry.repo_url, field="repo_url", max_length=REPO_MAX_LENGTH),
    )
    object.__setattr__(
        entry,
        "demo_url",
        clean_optional_text(entry.demo_url, field="demo_url", max_length=URL_MAX_LENGTH),
    )
    object.__setattr__(
        entry,
        "category",
        clean_optional_text(entry.category, field="category", max_length=TOPIC_MAX_LENGTH),
    )


def _clean_project_collections(entry: ProjectEntry) -> None:
    object.__setattr__(
        entry,
        "highlights",
        _clean_items(entry.highlights, field_name="highlight", max_length=TEXT_MAX_LENGTH),
    )
    object.__setattr__(
        entry,
        "technologies",
        _clean_items(entry.technologies, field_name="technology", max_length=ITEM_MAX_LENGTH),
    )
    if len(entry.topics) > MAX_ITEMS_PER_GROUP:
        raise DomainValidationError(f"topics must have at most {MAX_ITEMS_PER_GROUP} items")
    object.__setattr__(
        entry,
        "topics",
        _clean_items(entry.topics, field_name="topic", max_length=TOPIC_MAX_LENGTH),
    )
