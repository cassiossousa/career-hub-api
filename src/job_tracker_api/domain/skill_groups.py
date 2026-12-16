"""Skill-group catalog domain: definitions, ordering, labels, errors.

``skill_groups`` rows are user-managed slug ``name`` + ``position`` entries
that the technical-skill catalog and resume ``skill_groups`` reference. Group
labels reuse the same locale -> label map shape as skill labels; the shared
``clean_labels`` helper lives here so both domains normalize identically.
See ``.agents/context/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType

from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    clean_locale,
    clean_optional_text,
    clean_skill_group_name,
)

SKILL_LABEL_MAX_LENGTH = 100
MAX_SKILL_LABEL_LOCALES = 20


class SkillGroupNotFoundError(LookupError):
    """Raised when a referenced skill group does not exist."""


class DuplicateSkillGroupError(DuplicateJobError):
    """Raised when a skill-group name collides with an existing group."""


class SkillGroupInUseError(ValueError):
    """Raised when deleting a skill group that still owns catalog skills."""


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


@dataclass(frozen=True, slots=True)
class SkillGroupDefinition:
    """Persisted skill-group catalog entry: slug ``name`` + display ``position``."""

    name: str
    position: int
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", clean_skill_group_name(self.name))
        if self.position < 0:
            raise DomainValidationError("position must be non-negative")


@dataclass(frozen=True, slots=True)
class SkillGroupSummary:
    """Read model for one group: definition fields plus its skill count."""

    name: str
    position: int
    skill_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class SkillGroupLabels:
    """Per-locale display labels for one skill group."""

    group: str
    labels: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "group", clean_skill_group_name(self.group))
        object.__setattr__(self, "labels", clean_labels(self.labels))
