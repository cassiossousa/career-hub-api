"""Shared validation primitives for domain types."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import NewType

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_PAGE_OFFSET = 1_000_000
# Postgres BIGINT ceiling: larger IDs overflow at the driver (DataError -> 500)
# instead of producing a clean 422.
BIGINT_MAX = 9_223_372_036_854_775_807
# Largest integer exactly representable as a JSON number (2**53 - 1). API
# request-body schemas bound IDs by this: FastAPI serializes larger bounds as
# floats (9.223372036854776e+18), which lets fuzzers generate values the
# server must reject. Path/query params still use BIGINT_MAX.
ID_MAX = 9_007_199_254_740_991

JobId = NewType("JobId", int)
JobNoteId = NewType("JobNoteId", int)
ApplicationId = NewType("ApplicationId", int)
ApplicationEventId = NewType("ApplicationEventId", int)
InterviewId = NewType("InterviewId", int)
TouchpointId = NewType("TouchpointId", int)
ContactId = NewType("ContactId", int)
OfferId = NewType("OfferId", int)
CoverLetterId = NewType("CoverLetterId", int)
FilterPresetId = NewType("FilterPresetId", int)
IngestionRunId = NewType("IngestionRunId", int)
PortfolioId = NewType("PortfolioId", int)
ResumeId = NewType("ResumeId", int)
SkillId = NewType("SkillId", int)
ApplyRunId = NewType("ApplyRunId", int)

LOCALE_PATTERN = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")
LOCALE_MAX_LENGTH = 16
TEXT_MAX_LENGTH = 2000
MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

TAG_MAX_COUNT = 20
TAG_MAX_LENGTH = 40
TAG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

SKILL_GROUP_NAME_MAX_LENGTH = 50
SKILL_GROUP_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class DomainValidationError(ValueError):
    """Raised when a domain invariant is violated."""


class JobNotFoundError(LookupError):
    """Raised when a referenced job does not exist."""


class PortfolioNotFoundError(LookupError):
    """Raised when the singleton portfolio does not exist."""


class DuplicateJobError(ValueError):
    """Raised when a job posting violates a uniqueness constraint."""


def _strip_nul(value: str) -> str:
    """Remove NUL bytes: Postgres text/jsonb cannot store ``\\x00`` (500 at
    the driver), and JSON Schema cannot forbid them per-field, so boundary
    cleaning drops them instead of rejecting schema-valid input."""
    return value.replace("\x00", "")


def clean_text(value: str, *, field: str, max_length: int) -> str:
    """Strip, require non-empty, and bound length for a text field."""
    cleaned = _strip_nul(value).strip()
    if not cleaned:
        raise DomainValidationError(f"{field} is required")
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def clean_optional_text(value: str | None, *, field: str, max_length: int) -> str | None:
    """Strip and bound an optional text field; blank becomes None."""
    if value is None:
        return None
    cleaned = _strip_nul(value).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise DomainValidationError(f"{field} must be at most {max_length} characters")
    return cleaned


def clean_locale(value: str, *, field: str = "locale") -> str:
    """Strip and validate a BCP-47-style locale tag (``en``, ``pt-BR``)."""
    cleaned = clean_text(value, field=field, max_length=LOCALE_MAX_LENGTH)
    if not LOCALE_PATTERN.match(cleaned):
        raise DomainValidationError(f"{field} must match {LOCALE_PATTERN.pattern}")
    return cleaned


def _clean_tag(raw: str, *, field: str) -> str | None:
    tag = _strip_nul(raw).strip().lower()
    if not tag:
        return None
    if len(tag) > TAG_MAX_LENGTH or not TAG_PATTERN.match(tag):
        raise DomainValidationError(
            f"{field} entries must be lowercase slugs of at most {TAG_MAX_LENGTH} characters"
        )
    return tag


def clean_tags(
    value: tuple[str, ...] | list[str] | None, *, field: str = "tags"
) -> tuple[str, ...]:
    """Normalize tags to a sorted, deduplicated slug tuple.

    Entries are lowercased and stripped; blanks are dropped. Anything that
    is not a lowercase slug (``python``, ``full-stack``) is rejected so the
    stored set stays queryable. ``None`` means "no tags".
    """
    if value is None:
        return ()
    tags = [tag for tag in (_clean_tag(raw, field=field) for raw in value) if tag is not None]
    unique = list(dict.fromkeys(tags))
    if len(unique) > TAG_MAX_COUNT:
        raise DomainValidationError(f"{field} must have at most {TAG_MAX_COUNT} entries")
    return tuple(sorted(unique))


def clean_skill_group_name(value: str) -> str:
    """Normalize a skill-group key: trimmed, lowercased lowercase slug.

    Group keys are user-managed catalog entries (see ``skill_groups``), so
    any well-formed slug is valid — referential integrity is enforced by the
    service/repository layer, not by a closed enum.
    """
    cleaned = clean_text(value, field="category", max_length=SKILL_GROUP_NAME_MAX_LENGTH).lower()
    if not SKILL_GROUP_NAME_PATTERN.match(cleaned):
        raise DomainValidationError(f"category must match {SKILL_GROUP_NAME_PATTERN.pattern}")
    return cleaned


def as_enum_tuple[EnumT: StrEnum](
    value: tuple[EnumT | str, ...], enum_cls: type[EnumT]
) -> tuple[EnumT, ...]:
    """Coerce each tuple item to the enum; members pass through unchanged."""
    return tuple(enum_cls(item) for item in value)


def coerce_opt_enum[EnumT: StrEnum](
    value: EnumT | str | None, enum_cls: type[EnumT]
) -> EnumT | None:
    """Coerce a str-or-member to the enum; ``None`` and members pass through."""
    if value is None or isinstance(value, enum_cls):
        return value
    return enum_cls(value)


FORM_FIELD_KEY_MAX_LENGTH = 200
FORM_FIELD_LABEL_MAX_LENGTH = 300


def clean_form_field_texts(key: str, label: str) -> tuple[str, str]:
    """Shared key/label cleaning for form-field-like records."""
    return (
        clean_text(key, field="field key", max_length=FORM_FIELD_KEY_MAX_LENGTH),
        clean_text(label, field="field label", max_length=FORM_FIELD_LABEL_MAX_LENGTH),
    )


SKILL_LABEL_MAX_LENGTH = 100
MAX_SKILL_LABEL_LOCALES = 20


def clean_labels(value: Mapping[str, str] | None) -> Mapping[str, str]:
    """Normalize a locale -> label map: valid BCP-47 keys, bounded labels.

    Blank labels drop their locale entry so callers can clear a translation
    by omitting it; the result is read-only for frozen domain entities.
    """
    if value is None:
        return MappingProxyType({})
    cleaned: dict[str, str] = {}
    for raw_locale, raw_label in value.items():
        locale = clean_locale(raw_locale, field="labels")
        label = clean_optional_text(raw_label, field="labels", max_length=SKILL_LABEL_MAX_LENGTH)
        if label is None:
            continue
        cleaned[locale] = label
    if len(cleaned) > MAX_SKILL_LABEL_LOCALES:
        raise DomainValidationError(f"labels must have at most {MAX_SKILL_LABEL_LOCALES} locales")
    return MappingProxyType(cleaned)


def as_mapping(value: object) -> Mapping[str, object]:
    """Narrow a JSONB value to an object mapping."""
    if not isinstance(value, Mapping):
        raise DomainValidationError("expected an object")
    return value


def as_opt_int(value: object) -> int | None:
    """Narrow a JSONB scalar to int|None; bools are rejected."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise DomainValidationError("expected an integer")
    if isinstance(value, int):
        return value
    return int(str(value))


def entries_from[EntryT](
    value: object, factory: Callable[[Mapping[str, object]], EntryT]
) -> tuple[EntryT, ...]:
    """Parse a JSONB list of objects through ``factory``; non-lists -> ()."""
    if not isinstance(value, list):
        return ()
    return tuple(factory(item) for item in value if isinstance(item, Mapping))


def validate_month(value: str, *, field_name: str) -> str:
    """Require a cleaned ``YYYY-MM`` month string."""
    cleaned = clean_text(value, field=field_name, max_length=7)
    if not MONTH_PATTERN.match(cleaned):
        raise DomainValidationError(f"{field_name} must be YYYY-MM")
    return cleaned
