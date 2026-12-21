"""Portfolio domain aggregate: document, filters, entity, repository protocol.

The singleton portfolio holds shared, locale-independent ``filters`` plus a
``documents`` map of one :class:`PortfolioContent` per locale. Leaf content
types live in ``portfolio_content.py`` (profile header, links, skill
groups), ``portfolio_experience.py`` (experience entries), and
``portfolio_projects.py`` (projects) and are re-exported here so
``domain.portfolio`` import paths stay stable. See
``.agents/context/0010-job-tracker-domain.md`` and
``.agents/context/0012-single-locale-documents.md``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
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
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
    SkillGroup,
)
from job_tracker_api.domain.portfolio_experience import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.portfolio_filters import (
    MAX_FILTER_LOCATION_LENGTH,
    MAX_FILTER_LOCATIONS,
    PortfolioFilters,
)
from job_tracker_api.domain.portfolio_projects import (
    MAX_EXPERIENCE_ENTRIES,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    REPO_MAX_LENGTH,
    SLUG_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
    URL_MAX_LENGTH,
    ProjectEntry,
)
from job_tracker_api.domain.validation import (
    TEXT_MAX_LENGTH,
    DomainValidationError,
    PortfolioId,
    as_mapping,
    clean_locale,
    clean_optional_text,
    clean_text,
    entries_from,
)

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
    "assert_no_banned_typography",
    "documents_from",
]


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
        _require_content_bounds(self)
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
        # ``skill_groups`` is derived output, not stored input: legacy
        # curated values (and ``summary_skills``/bullet ``skills`` keys) are
        # tolerated and discarded here; readers re-derive on every read.
        return cls(
            basics=PortfolioBasics.from_dict(as_mapping(data["basics"])),
            summary=str(data.get("summary") or ""),
            experience=entries_from(data.get("experience"), ExperienceEntry.from_dict),
            projects=entries_from(data.get("projects"), ProjectEntry.from_dict),
            languages=entries_from(data.get("languages"), PortfolioLanguage.from_dict),
        )


def _require_content_bounds(content: PortfolioContent) -> None:
    for value, limit, name, unit in (
        (content.experience, MAX_EXPERIENCE_ENTRIES, "experience", "entries"),
        (content.skill_groups, MAX_SKILL_GROUPS, "skill_groups", "groups"),
        (content.projects, MAX_PROJECTS, "projects", "entries"),
        (content.languages, MAX_PORTFOLIO_LANGUAGES, "languages", "entries"),
    ):
        if len(value) > limit:
            raise DomainValidationError(f"{name} must have at most {limit} {unit}")


# AI-typography giveaways banned from stored portfolio prose: dash
# codepoints U+2010-U+2015, ellipsis U+2026, curly quotes U+2018/U+2019/
# U+201C/U+201D. Content uses plain "-" and straight quotes only;
# accented letters stay legal for pt-BR text.
BANNED_TYPOGRAPHY = re.compile(r"[\u2010-\u2015\u2026\u2018\u2019\u201C\u201D]")


def _content_children(node: object, trail: str) -> Iterator[tuple[object, str]]:
    if isinstance(node, Mapping):
        for key, item in node.items():
            yield item, f"{trail}.{key}" if trail else str(key)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield item, f"{trail}[{index}]"


def _iter_content_text(value: object, trail: str = "") -> Iterator[tuple[str, str]]:
    stack = [(value, trail)]
    while stack:
        node, node_trail = stack.pop()
        if isinstance(node, str):
            yield node_trail, node
        else:
            stack.extend(_content_children(node, node_trail))


def assert_no_banned_typography(content: PortfolioContent) -> None:
    """Reject AI-typography giveaways anywhere in portfolio text.

    Write-side only: reads must keep tolerating legacy stored content, so
    this runs from the upsert path, never from ``from_dict``.
    """
    for trail, text in _iter_content_text(content.to_dict()):
        match = BANNED_TYPOGRAPHY.search(text)
        if match is None:
            continue
        code = f"U+{ord(match[0]):04X}"
        raise DomainValidationError(f"{trail or 'content'} contains banned typography {code}")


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


# --- languages ---------------------------------------------------------


LANGUAGE_LABEL_MAX_LENGTH = 100
PROFICIENCY_MAX_LENGTH = 100
MAX_LANGUAGE_LABEL_LOCALES = 20
MAX_PORTFOLIO_LANGUAGES = 20

FALLBACK_LOCALE = "en"


class LanguageName(StrEnum):
    """Canonical spoken-language identifiers."""

    ENGLISH = "english"
    PORTUGUESE = "portuguese"
    SPANISH = "spanish"
    FRENCH = "french"
    GERMAN = "german"


class LanguageProficiency(StrEnum):
    """Well-known proficiency levels (CEFR plus native).

    Stored proficiency is free text; this enum only recognizes canonical
    values so display resolution can humanize them (``c1`` -> ``C1``).
    Anything else renders verbatim.
    """

    NATIVE = "native"
    C2 = "c2"
    C1 = "c1"
    B2 = "b2"
    B1 = "b1"
    A2 = "a2"
    A1 = "a1"


def _humanize(value: str) -> str:
    return value.replace("_", " ").capitalize()


def _clean_enum[EnumT: StrEnum](value: EnumT | str, enum_cls: type[EnumT]) -> EnumT:
    if isinstance(value, enum_cls):
        return value
    return enum_cls(str(value))


def _clean_label_entry(raw_labels: object) -> LanguageLabels:
    if isinstance(raw_labels, LanguageLabels):
        return raw_labels
    if not isinstance(raw_labels, Mapping):
        raise DomainValidationError("labels must map locales to objects")
    return LanguageLabels.from_mapping(as_mapping(raw_labels))


def clean_language_labels(
    value: Mapping[str, object] | None,
) -> Mapping[str, LanguageLabels]:
    """Normalize a locale -> {name, proficiency} override map.

    Blank fields drop out; a locale whose overrides are both blank is
    removed entirely. The result is read-only for frozen domain entities.
    """
    if value is None:
        return MappingProxyType({})
    cleaned: dict[str, LanguageLabels] = {}
    for raw_locale, raw_labels in value.items():
        locale = clean_locale(str(raw_locale), field="labels")
        labels = _clean_label_entry(raw_labels)
        if labels.name is None and labels.proficiency is None:
            continue
        cleaned[locale] = labels
    if len(cleaned) > MAX_LANGUAGE_LABEL_LOCALES:
        raise DomainValidationError(
            f"labels must have at most {MAX_LANGUAGE_LABEL_LOCALES} locales"
        )
    return MappingProxyType(cleaned)


@dataclass(frozen=True, slots=True)
class LanguageLabels:
    """Per-locale display overrides for one language entry's fields."""

    name: str | None = None
    proficiency: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "name",
            clean_optional_text(
                self.name, field="labels.name", max_length=LANGUAGE_LABEL_MAX_LENGTH
            ),
        )
        object.__setattr__(
            self,
            "proficiency",
            clean_optional_text(
                self.proficiency, field="labels.proficiency", max_length=LANGUAGE_LABEL_MAX_LENGTH
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "proficiency": self.proficiency}

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> LanguageLabels:
        raw_name = data.get("name")
        raw_proficiency = data.get("proficiency")
        return cls(
            name=str(raw_name) if raw_name is not None else None,
            proficiency=str(raw_proficiency) if raw_proficiency is not None else None,
        )


@dataclass(frozen=True, slots=True)
class PortfolioLanguage:
    """A spoken language with proficiency and per-locale display labels."""

    language: LanguageName
    proficiency: str
    labels: Mapping[str, LanguageLabels] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "language", _clean_enum(self.language, LanguageName))
        object.__setattr__(
            self,
            "proficiency",
            clean_text(self.proficiency, field="proficiency", max_length=PROFICIENCY_MAX_LENGTH),
        )
        object.__setattr__(self, "labels", clean_language_labels(self.labels))

    def _label(self, locale: str, attr: str) -> str | None:
        for candidate in (locale, FALLBACK_LOCALE):
            entry = self.labels.get(candidate)
            if entry is None:
                continue
            value = getattr(entry, attr)
            if isinstance(value, str) and value:
                return value
        return None

    def display_name(self, locale: str) -> str:
        """Resolved display name: locale labels -> 'en' labels -> humanized enum."""
        return self._label(locale, "name") or _humanize(self.language.value)

    def display_proficiency(self, locale: str) -> str:
        """Resolved proficiency label with the same fallback chain."""
        override = self._label(locale, "proficiency")
        if override:
            return override
        try:
            return _humanize(LanguageProficiency(self.proficiency.lower()).value)
        except ValueError:
            return self.proficiency

    def to_dict(self) -> dict[str, object]:
        return {
            "language": self.language.value,
            "proficiency": self.proficiency,
            "labels": {locale: labels.to_dict() for locale, labels in self.labels.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> PortfolioLanguage:
        raw_labels = data.get("labels")
        labels: dict[str, LanguageLabels] = {}
        if isinstance(raw_labels, Mapping):
            for raw_locale, raw_entry in raw_labels.items():
                if not isinstance(raw_entry, Mapping):
                    raise DomainValidationError("labels must map locales to objects")
                labels[str(raw_locale)] = LanguageLabels.from_mapping(as_mapping(raw_entry))
        return cls(
            language=LanguageName(str(data["language"])),
            proficiency=str(data["proficiency"]),
            labels=labels,
        )
