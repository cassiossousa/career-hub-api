"""Technical-skill catalog and resume skills-section derivation.

``technical_skills`` is the canonical skill -> group catalog: each row maps a
base technical skill (``react``) to a ``SkillCategory`` group (``frontend``)
— the same taxonomy used by resume ``skill_groups``. Bullet-level skill tags
(``ExperienceBullet.skills``) and project ``technologies`` resolve against
this catalog (normalized, case-insensitive) to derive a grouped Technical
Skills section where every skill carries the experience/project evidence that
backs it. See ``docs/adr/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from job_tracker_api.domain.portfolio import (
    ExperienceEntry,
    ProjectEntry,
    SkillCategory,
)
from job_tracker_api.domain.validation import (
    DuplicateJobError,
    SkillId,
    clean_text,
)

SKILL_NAME_MAX_LENGTH = 100
MAX_SKILL_EVIDENCE = 10


class SkillNotFoundError(LookupError):
    """Raised when a referenced technical skill does not exist."""


class DuplicateSkillError(DuplicateJobError):
    """Raised when a skill name collides with an existing catalog entry."""


def skill_name_key(name: str) -> str:
    """Normalized lookup key: casefolded, whitespace-collapsed skill name."""
    return " ".join(name.split()).casefold()


def _clean_skill_name(value: str) -> str:
    return clean_text(value, field="name", max_length=SKILL_NAME_MAX_LENGTH)


def _clean_group(value: SkillCategory) -> SkillCategory:
    if isinstance(value, SkillCategory):
        return value
    return SkillCategory(str(value))


@dataclass(frozen=True, slots=True)
class SkillDraft:
    """Validated input for cataloging a technical skill."""

    name: str
    group: SkillCategory

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _clean_skill_name(self.name))
        object.__setattr__(self, "group", _clean_group(self.group))


@dataclass(frozen=True, slots=True)
class SkillPatch:
    """Partial update for a catalog entry; ``None`` means unchanged."""

    name: str | None = None
    group: SkillCategory | None = None

    def __post_init__(self) -> None:
        if self.name is not None:
            object.__setattr__(self, "name", _clean_skill_name(self.name))
        if self.group is not None:
            object.__setattr__(self, "group", _clean_group(self.group))


@dataclass(frozen=True, slots=True)
class TechnicalSkill:
    """Persisted skill -> group mapping."""

    id: SkillId
    name: str
    group: SkillCategory
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _clean_skill_name(self.name))
        object.__setattr__(self, "group", _clean_group(self.group))


class SkillRepository(Protocol):
    """Persistence contract for the technical-skill catalog."""

    def list_all(
        self,
        *,
        group: SkillCategory | None,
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


class SkillEvidenceSource(StrEnum):
    """Where a derived skill's backing evidence comes from."""

    EXPERIENCE = "experience"
    PROJECT = "project"


@dataclass(frozen=True, slots=True)
class SkillEvidence:
    """One piece of experience/project backing a derived skill."""

    source: SkillEvidenceSource
    label: str
    text: str


@dataclass(frozen=True, slots=True)
class DerivedSkill:
    """A catalog skill plus the evidence entries that back it."""

    name: str
    evidence: tuple[SkillEvidence, ...]


@dataclass(frozen=True, slots=True)
class DerivedSkillGroup:
    """All derived skills belonging to one ``SkillCategory``."""

    category: SkillCategory
    items: tuple[DerivedSkill, ...]


@dataclass(frozen=True, slots=True)
class SkillsDerivation:
    """Derived technical-skills section: grouped skills + unmatched tags."""

    groups: tuple[DerivedSkillGroup, ...]
    unmatched: tuple[str, ...]


def _append_evidence(
    bucket: dict[str, list[SkillEvidence]],
    key: str,
    evidence: SkillEvidence,
) -> None:
    items = bucket.setdefault(key, [])
    if len(items) >= MAX_SKILL_EVIDENCE or evidence in items:
        return
    items.append(evidence)


def derive_skill_groups(
    experience: tuple[ExperienceEntry, ...],
    projects: tuple[ProjectEntry, ...],
    catalog: Mapping[str, TechnicalSkill],
) -> SkillsDerivation:
    """Group skill tags from resume experience/projects via the catalog.

    ``catalog`` maps :func:`skill_name_key` to the catalog row. Tags that do
    not resolve are collected into ``unmatched`` so callers can see which
    bullet/project skills still need cataloging.
    """
    evidence_by_key: dict[str, list[SkillEvidence]] = {}
    unmatched_names: dict[str, str] = {}

    def collect(tag: str, evidence: SkillEvidence) -> None:
        key = skill_name_key(tag)
        if not key:
            return
        if key in catalog:
            _append_evidence(evidence_by_key, key, evidence)
        else:
            unmatched_names.setdefault(key, tag.strip())

    for entry in experience:
        label = f"{entry.company} — {entry.role}"
        for bullet in entry.bullets:
            for tag in bullet.skills:
                collect(tag, SkillEvidence(SkillEvidenceSource.EXPERIENCE, label, bullet.text))
    for project in projects:
        for tag in project.technologies:
            collect(
                tag,
                SkillEvidence(SkillEvidenceSource.PROJECT, project.title, project.summary),
            )

    by_category: dict[SkillCategory, list[DerivedSkill]] = {}
    for key, items in evidence_by_key.items():
        skill = catalog[key]
        derived = DerivedSkill(name=skill.name, evidence=tuple(items))
        by_category.setdefault(skill.group, []).append(derived)

    groups = tuple(
        DerivedSkillGroup(
            category=category,
            items=tuple(sorted(items, key=lambda item: skill_name_key(item.name))),
        )
        for category, items in sorted(
            by_category.items(), key=lambda pair: list(SkillCategory).index(pair[0])
        )
    )
    unmatched = tuple(sorted(unmatched_names.values(), key=skill_name_key))
    return SkillsDerivation(groups=groups, unmatched=unmatched)
