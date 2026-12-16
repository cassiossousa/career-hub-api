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
    )


class TestProjectEntry:
    def test_requires_slug_title_summary(self) -> None:
        with pytest.raises(DomainValidationError):
            _entry(slug="  ")
        with pytest.raises(DomainValidationError):
            _entry(title="")

    def test_negative_stars_rejected(self) -> None:
        with pytest.raises(DomainValidationError, match="stars"):
            _entry(stars=-1)

    def test_topics_capped(self) -> None:
        topics = tuple(f"t{i}" for i in range(MAX_ITEMS_PER_GROUP + 1))
        with pytest.raises(DomainValidationError, match="topics"):
            _entry(topics=topics)

    def test_dict_roundtrip(self) -> None:
        entry = _entry(
            highlights=("Shipped it",),
            technologies=("Python",),
            featured=True,
            stars=10,
        )
        assert ProjectEntry.from_dict(entry.to_dict()) == entry

    def test_from_dict_missing_optionals(self) -> None:
        entry = ProjectEntry.from_dict({"slug": "s", "title": "t", "summary": "s"})
        assert entry.featured is False
        assert entry.stars is None
        assert entry.highlights == ()
