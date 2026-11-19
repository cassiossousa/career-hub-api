"""Shared validation primitives for domain types."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import NewType

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_PAGE_OFFSET = 1_000_000
# Postgres BIGINT ceiling: larger IDs overflow at the driver (DataError -> 500)
# instead of producing a clean 422.
BIGINT_MAX = 9_223_372_036_854_775_807

JobId = NewType("JobId", int)
ApplicationId = NewType("ApplicationId", int)
PortfolioId = NewType("PortfolioId", int)

LOCALE_PATTERN = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")
LOCALIZED_TEXT_MAX_LENGTH = 2000


class DomainValidationError(ValueError):
    """Raised when a domain invariant is violated."""


class JobNotFoundError(LookupError):
    """Raised when a referenced job does not exist."""


class PortfolioNotFoundError(LookupError):
    """Raised when the singleton portfolio does not exist."""


class DuplicateJobError(ValueError):
    """Raised when a job posting violates a uniqueness constraint."""


def clean_text(value: str, *, field: str, max_length: int) -> str:
    """Strip, require non-empty, and bound length for a text field."""
    cleaned = value.strip()
    if not cleaned:
        raise DomainValidationError(f"{field} is required")
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def clean_optional_text(value: str | None, *, field: str, max_length: int) -> str | None:
    """Strip and bound an optional text field; blank becomes None."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


@dataclass(frozen=True, slots=True)
class LocalizedText:
    """A map of locale -> text. At least one locale is required."""

    translations: Mapping[str, str]

    def __post_init__(self) -> None:
        if not self.translations:
            raise DomainValidationError("localized text requires at least one locale")
        cleaned: dict[str, str] = {}
        for locale, raw in self.translations.items():
            if not LOCALE_PATTERN.match(locale):
                raise DomainValidationError(f"invalid locale '{locale}'")
            value = raw.strip()
            if not value:
                raise DomainValidationError(f"translation for '{locale}' is empty")
            if len(value) > LOCALIZED_TEXT_MAX_LENGTH:
                raise DomainValidationError(
                    f"translation for '{locale}' must be at most "
                    f"{LOCALIZED_TEXT_MAX_LENGTH} characters"
                )
            cleaned[locale] = value
        object.__setattr__(self, "translations", cleaned)

    def to_dict(self) -> dict[str, str]:
        """Serialize to a plain dict for JSONB storage."""
        return dict(self.translations)

    @classmethod
    def from_dict(cls, data: Mapping[str, str]) -> LocalizedText:
        """Deserialize from a JSONB dict."""
        return cls(translations=dict(data))

    def get(self, locale: str, *, default: str | None = None) -> str | None:
        """Return the translation for a locale, or default."""
        return self.translations.get(locale, default)

    def primary(self) -> str:
        """Return a deterministic translation (first locale alphabetically)."""
        return self.translations[min(self.translations)]


def as_enum_tuple[EnumT: StrEnum](
    value: tuple[EnumT | str, ...], enum_cls: type[EnumT]
) -> tuple[EnumT, ...]:
    """Coerce each tuple item to the enum; members pass through unchanged."""
    return tuple(enum_cls(item) for item in value)
