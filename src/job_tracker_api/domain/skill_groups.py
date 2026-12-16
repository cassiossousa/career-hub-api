"""Skill-group catalog domain: definitions, ordering, labels, errors.

``skill_groups`` rows are user-managed slug ``name`` + ``position`` entries
that the technical-skill catalog and resume ``skill_groups`` reference. Group
labels reuse the same locale -> label map shape as skill labels; the shared
``clean_labels`` helper lives in ``domain.validation`` so both domains
normalize identically.
See ``.agents/context/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from job_tracker_api.domain.validation import (
    DomainValidationError,
    DuplicateJobError,
    clean_labels,
    clean_skill_group_name,
)


class SkillGroupNotFoundError(LookupError):
    """Raised when a referenced skill group does not exist."""


class DuplicateSkillGroupError(DuplicateJobError):
    """Raised when a skill-group name collides with an existing group."""


class SkillGroupInUseError(ValueError):
    """Raised when deleting a skill group that still owns catalog skills."""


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
