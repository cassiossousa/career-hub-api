"""Unit tests for project entry domain type (domain.portfolio_projects)."""

from __future__ import annotations

from typing import TypedDict, Unpack

import pytest

from job_tracker_api.domain.portfolio_content import MAX_ITEMS_PER_GROUP
from job_tracker_api.domain.portfolio_projects import ProjectEntry
from job_tracker_api.domain.validation import DomainValidationError


class _EntryKwargs(TypedDict, total=False):
    slug: str
    title: str
    summary: str
    highlights: tuple[str, ...]
    technologies: tuple[str, ...]
    topics: tuple[str, ...]
    featured: bool
    stars: int | None
    repo_url: str | None
    demo_url: str | None
    category: str | None


def _entry(**kw: Unpack[_EntryKwargs]) -> ProjectEntry:
    return ProjectEntry(
        slug=kw.get("slug", "api"),
        title=kw.get("title", "API"),
        summary=kw.get("summary", "Did things"),
        highlights=kw.get("highlights", ()),
        technologies=kw.get("technologies", ()),
        topics=kw.get("topics", ()),
        featured=kw.get("featured", False),
        stars=kw.get("stars"),
        repo_url=kw.get("repo_url"),
        demo_url=kw.get("demo_url"),
        category=kw.get("category"),
    )


class TestProjectEntry:
    def test_requires_slug_title_summary(self) -> None:
        with pytest.raises(DomainValidationError):
            _entry(slug="  ")
        with pytest.raises(DomainValidationError):
            _entry(title="")

    def test_negative_stars_rejected(self) -> None:
        with pytest.raises(DomainValidationError, match=r"^stars must be non-negative$"):
            _entry(stars=-1)

    def test_topics_capped(self) -> None:
        topics = tuple(f"t{i}" for i in range(MAX_ITEMS_PER_GROUP + 1))
        with pytest.raises(
            DomainValidationError,
            match=rf"^topics must have at most {MAX_ITEMS_PER_GROUP} items$",
        ):
            _entry(topics=topics)

    def test_topics_at_limit_accepted(self) -> None:
        topics = tuple(f"t{i}" for i in range(MAX_ITEMS_PER_GROUP))
        assert _entry(topics=topics).topics == topics

    def test_dict_roundtrip(self) -> None:
        entry = _entry(
            highlights=("Shipped it",),
            technologies=("Python",),
            featured=True,
            stars=10,
            repo_url="https://github.com/x/y",
            demo_url="https://demo.example.com",
            category="backend",
        )
        assert ProjectEntry.from_dict(entry.to_dict()) == entry

    def test_from_dict_preserves_optional_urls_and_category(self) -> None:
        entry = ProjectEntry.from_dict(
            {
                "slug": "s",
                "title": "t",
                "summary": "s",
                "repo_url": "https://repo.example.com",
                "demo_url": "https://demo.example.com",
                "category": "backend",
            }
        )
        assert entry.repo_url == "https://repo.example.com"
        assert entry.demo_url == "https://demo.example.com"
        assert entry.category == "backend"

    def test_from_dict_missing_optionals(self) -> None:
        entry = ProjectEntry.from_dict({"slug": "s", "title": "t", "summary": "s"})
        assert entry.featured is False
        assert entry.stars is None
        assert entry.highlights == ()

    @pytest.mark.parametrize(
        ("field", "limit"),
        [
            ("slug", 200),
            ("title", 200),
            ("summary", 2000),
            ("repo_url", 200),
            ("demo_url", 2000),
            ("category", 80),
        ],
    )
    def test_text_field_length_boundaries(self, field: str, limit: int) -> None:
        ok = _entry()
        object.__setattr__(ok, field, "x" * limit)
        ProjectEntry.__post_init__(ok)
        assert getattr(ok, field) == "x" * limit
        bad = _entry()
        object.__setattr__(bad, field, "x" * (limit + 1))
        with pytest.raises(
            DomainValidationError,
            match=rf"^{field} must be at most {limit} characters$",
        ):
            ProjectEntry.__post_init__(bad)

    def test_optional_urls_and_category_blank_become_none(self) -> None:
        entry = _entry(repo_url="  ", demo_url=" ", category="\t")
        assert entry.repo_url is None
        assert entry.demo_url is None
        assert entry.category is None

    def test_highlights_and_technologies_items_bounded(self) -> None:
        with pytest.raises(
            DomainValidationError, match=r"^highlight must be at most 2000 characters$"
        ):
            _entry(highlights=("h" * 2001,))
        with pytest.raises(
            DomainValidationError, match=r"^technology must be at most 100 characters$"
        ):
            _entry(technologies=("t" * 101,))
        with pytest.raises(DomainValidationError, match=r"^topic must be at most 80 characters$"):
            _entry(topics=("t" * 81,))
        ok = _entry(highlights=("h" * 2000,), technologies=("t" * 100,), topics=("t" * 80,))
        assert ok.highlights == ("h" * 2000,)

    def test_from_dict_featured_and_stars_coercion(self) -> None:
        entry = ProjectEntry.from_dict(
            {"slug": "s", "title": "t", "summary": "s", "featured": "yes", "stars": "42"}
        )
        assert entry.featured is True
        assert entry.stars == 42
        falsy = ProjectEntry.from_dict(
            {"slug": "s", "title": "t", "summary": "s", "featured": 0, "stars": None}
        )
        assert falsy.featured is False
        assert falsy.stars is None

    def test_from_dict_non_list_collections_become_empty(self) -> None:
        entry = ProjectEntry.from_dict(
            {
                "slug": "s",
                "title": "t",
                "summary": "s",
                "highlights": "junk",
                "technologies": 5,
                "topics": None,
            }
        )
        assert entry.highlights == ()
        assert entry.technologies == ()
        assert entry.topics == ()

    def test_from_dict_text_tuple_skips_non_strings(self) -> None:
        entry = ProjectEntry.from_dict(
            {"slug": "s", "title": "t", "summary": "s", "highlights": ["a", 1, "b"]}
        )
        assert entry.highlights == ("a", "b")

    def test_stars_zero_and_none_allowed(self) -> None:
        assert _entry(stars=0).stars == 0
        assert _entry(stars=None).stars is None

    def test_from_dict_highlight_item_message(self) -> None:
        with pytest.raises(
            DomainValidationError, match=r"^highlight must be at most 2000 characters$"
        ):
            ProjectEntry.from_dict(
                {"slug": "s", "title": "t", "summary": "s", "highlights": ["h" * 2001]}
            )
