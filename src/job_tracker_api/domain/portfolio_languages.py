"""Portfolio spoken-language entries: canonical language + free-text level.

Each :class:`PortfolioLanguage` pairs a canonical language with a free-text
proficiency level and a ``labels`` map of per-locale display overrides
(``name`` and/or ``proficiency``), mirroring the technical-skill ``labels``
mechanism in ``domain.skills``. See ``.agents/context/0012-single-locale-documents.md``
and ``.agents/context/0026-public-portfolio-languages.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

from job_tracker_api.domain.validation import (
    DomainValidationError,
    as_mapping,
    clean_locale,
    clean_optional_text,
    clean_text,
)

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
