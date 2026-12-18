"""Technical-skill catalog: base skills mapped to user-managed groups.

``technical_skills`` is the canonical skill -> group catalog: each row maps a
base technical skill (``react``) to a skill-group slug (``frontend``) — the
same taxonomy used by resume ``skill_groups``. Groups are user-managed rows in
``skill_groups`` (slug ``name`` + ``position`` ordering). Resume text —
Work Experience bullets and project summary/highlights/technologies — is
matched against this catalog (canonical names plus per-locale ``labels``,
case-insensitive, phrase-boundary aware) to derive a grouped Technical
Skills section — the derivation itself lives in ``skill_derivation`` and
``skill_text_match``. See ``.agents/context/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from job_tracker_api.domain.skill_groups import (
    SkillGroupDefinition,
    SkillGroupLabels,
)
from job_tracker_api.domain.validation import (
    DuplicateJobError,
    SkillId,
    clean_labels,
    clean_skill_group_name,
    clean_text,
)

SKILL_NAME_MAX_LENGTH = 100


class SkillNotFoundError(LookupError):
    """Raised when a referenced technical skill does not exist."""


class DuplicateSkillError(DuplicateJobError):
    """Raised when a skill name collides with an existing catalog entry."""


def skill_name_key(name: str) -> str:
    """Normalized lookup key: casefolded, whitespace-collapsed skill name."""
    return " ".join(name.split()).casefold()


def _clean_skill_name(value: str) -> str:
    return clean_text(value, field="name", max_length=SKILL_NAME_MAX_LENGTH)


def _clean_group(value: str) -> str:
    return clean_skill_group_name(value)


@dataclass(frozen=True, slots=True)
class SkillDraft:
    """Validated input for cataloging a technical skill."""

    name: str
    group: str
    labels: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _clean_skill_name(self.name))
        object.__setattr__(self, "group", _clean_group(self.group))
        object.__setattr__(self, "labels", clean_labels(self.labels))


@dataclass(frozen=True, slots=True)
class SkillPatch:
    """Partial update for a catalog entry; ``None`` means unchanged."""

    name: str | None = None
    group: str | None = None
    labels: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        if self.name is not None:
            object.__setattr__(self, "name", _clean_skill_name(self.name))
        if self.group is not None:
            object.__setattr__(self, "group", _clean_group(self.group))
        if self.labels is not None:
            object.__setattr__(self, "labels", clean_labels(self.labels))


@dataclass(frozen=True, slots=True)
class TechnicalSkill:
    """Persisted skill -> group mapping with per-locale display labels."""

    id: SkillId
    name: str
    group: str
    created_at: datetime
    updated_at: datetime
    labels: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _clean_skill_name(self.name))
        object.__setattr__(self, "group", _clean_group(self.group))
        object.__setattr__(self, "labels", clean_labels(self.labels))


class SkillRepository(Protocol):
    """Persistence contract for the technical-skill catalog."""

    def list_all(
        self,
        *,
        group: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        """Return skills ordered by name, optionally filtered by group."""
        ...

    def list_catalog(self) -> list[TechnicalSkill]:
        """Return every catalog row for derivation (unpaginated)."""
        ...

    def get(self, skill_id: SkillId) -> TechnicalSkill | None:
        """Return a single skill by id, or None."""
        ...

    def get_by_name_key(self, name_key: str) -> TechnicalSkill | None:
        """Return the skill whose normalized name matches, or None."""
        ...

    def add(self, draft: SkillDraft) -> TechnicalSkill:
        """Persist a validated draft and return the stored skill."""
        ...

    def update(self, skill_id: SkillId, patch: SkillPatch) -> TechnicalSkill | None:
        """Apply a partial update and return the updated skill, or None."""
        ...

    def delete(self, skill_id: SkillId) -> bool:
        """Delete a skill; return False when it does not exist."""
        ...

    def list_groups(self) -> list[SkillGroupDefinition]:
        """Return every skill group ordered by ``position`` then ``name``."""
        ...

    def get_group(self, name: str) -> SkillGroupDefinition | None:
        """Return a skill group by slug name, or None."""
        ...

    def group_skill_counts(self) -> dict[str, int]:
        """Return skill counts keyed by group slug (groups absent -> 0)."""
        ...

    def add_group(self, name: str) -> SkillGroupDefinition:
        """Persist a new group appended at the end of the ordering."""
        ...

    def rename_group(self, current_name: str, new_name: str) -> SkillGroupDefinition | None:
        """Rename a group's slug, cascading to skills and group labels.

        Return the updated group, or None when ``current_name`` is missing.
        """
        ...

    def delete_group(self, name: str) -> bool:
        """Delete a group and its labels; False when it does not exist.

        Callers must ensure no skills reference the group first — the
        persistence layer rejects the delete otherwise.
        """
        ...

    def list_group_labels(self) -> list[SkillGroupLabels]:
        """Return stored group-label rows (only groups that were labeled)."""
        ...

    def replace_group_labels(self, entry: SkillGroupLabels) -> SkillGroupLabels:
        """Upsert the label map for ``entry.group`` and return it."""
        ...
