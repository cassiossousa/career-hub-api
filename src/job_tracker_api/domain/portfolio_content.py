"""Portfolio leaf content types: profile header, links, skill groups.

One locale's document building blocks; experience entries live in
``portfolio_experience``, projects in ``portfolio_projects``, and the
aggregate document, filters, entity, and repository protocol live in
``portfolio.py``. See ``.agents/context/0010-job-tracker-domain.md`` and
``.agents/context/0012-single-locale-documents.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    clean_optional_text,
    clean_skill_group_name,
    clean_text,
    entries_from,
)

NAME_MAX_LENGTH = 200
LINK_URL_MAX_LENGTH = 2000
LINK_LABEL_MAX_LENGTH = 100
COMPANY_MAX_LENGTH = 200
ITEM_MAX_LENGTH = 100
MAX_BULLETS_PER_ENTRY = 50
MAX_LINKS = 20
MAX_ITEMS_PER_GROUP = 100


class PortfolioLinkKind(StrEnum):
    GITHUB = "github"
    LINKEDIN = "linkedin"
    WEBSITE = "website"
    EMAIL = "email"
    OTHER = "other"


def _as_str_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(item) for item in value)


def _text_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    items = tuple(item for item in value if isinstance(item, str))
    return _clean_items(items, field_name="highlight", max_length=TEXT_MAX_LENGTH)


def _clean_items(items: tuple[str, ...], *, field_name: str, max_length: int) -> tuple[str, ...]:
    return tuple(clean_text(item, field=field_name, max_length=max_length) for item in items)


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
    """Profile header: identity plus optional presentation fields."""

    full_name: str
    headline: str | None = None
    subtitle: str | None = None
    location: str | None = None
    pronouns: str | None = None
    links: tuple[PortfolioLink, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "full_name",
            clean_text(self.full_name, field="full_name", max_length=NAME_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "headline",
            clean_optional_text(self.headline, field="headline", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "subtitle",
            clean_optional_text(self.subtitle, field="subtitle", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "location",
            clean_optional_text(self.location, field="location", max_length=TEXT_MAX_LENGTH),
        )
        object.__setattr__(
            self,
            "pronouns",
            clean_optional_text(self.pronouns, field="pronouns", max_length=TEXT_MAX_LENGTH),
        )
        if len(self.links) > MAX_LINKS:
            raise DomainValidationError(f"links must have at most {MAX_LINKS} items")
        object.__setattr__(self, "links", tuple(self.links))

    def to_dict(self) -> dict[str, object]:
        return {
            "full_name": self.full_name,
            "headline": self.headline,
            "subtitle": self.subtitle,
            "location": self.location,
            "pronouns": self.pronouns,
            "links": [link.to_dict() for link in self.links],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioBasics:
        raw_headline = data.get("headline")
        raw_subtitle = data.get("subtitle")
        raw_location = data.get("location")
        raw_pronouns = data.get("pronouns")
        return cls(
            full_name=str(data["full_name"]),
            headline=str(raw_headline) if raw_headline is not None else None,
            subtitle=str(raw_subtitle) if raw_subtitle is not None else None,
            location=str(raw_location) if raw_location is not None else None,
            pronouns=str(raw_pronouns) if raw_pronouns is not None else None,
            links=entries_from(data.get("links"), PortfolioLink.from_dict),
        )


@dataclass(frozen=True, slots=True)
class SkillGroup:
    """A category of skills (e.g. frontend: [React, TypeScript])."""

    category: str
    items: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "category", clean_skill_group_name(self.category))
        if len(self.items) > MAX_ITEMS_PER_GROUP:
            raise DomainValidationError(f"items must have at most {MAX_ITEMS_PER_GROUP} per group")
        object.__setattr__(
            self,
            "items",
            _clean_items(self.items, field_name="skill", max_length=ITEM_MAX_LENGTH),
        )

    def to_dict(self) -> dict[str, object]:
        return {"category": self.category, "items": list(self.items)}

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SkillGroup:
        return cls(
            category=clean_skill_group_name(str(data["category"])),
            items=_as_str_list(data.get("items")),
        )
