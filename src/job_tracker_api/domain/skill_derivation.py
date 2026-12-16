"""Derived technical-skills section: grouped skills + evidence + unmatched.

``derive_skill_groups`` resolves bullet-level skill tags
(``ExperienceBullet.skills``) and project ``technologies`` against the
technical-skill catalog (normalized, case-insensitive) to derive a grouped
Technical Skills section where every skill carries the experience/project
evidence that backs it. See ``.agents/context/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from job_tracker_api.domain.portfolio import (
    ExperienceEntry,
    ProjectEntry,
)
from job_tracker_api.domain.skills import TechnicalSkill, skill_name_key

MAX_SKILL_EVIDENCE = 10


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
    """All derived skills belonging to one skill group."""

    category: str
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


class _SkillCollector:
    """Accumulates catalog-resolved evidence and unmatched tag names."""

    def __init__(self, catalog: Mapping[str, TechnicalSkill]) -> None:
        self.catalog = catalog
        self.evidence_by_key: dict[str, list[SkillEvidence]] = {}
        self.unmatched_names: dict[str, str] = {}

    def collect(self, tag: str, evidence: SkillEvidence) -> None:
        key = skill_name_key(tag)
        if not key:
            return
        if key in self.catalog:
            _append_evidence(self.evidence_by_key, key, evidence)
        else:
            self.unmatched_names.setdefault(key, tag.strip())


def _collect_entry_tags(collector: _SkillCollector, entry: ExperienceEntry) -> None:
    label = f"{entry.company} — {entry.role}"
    for bullet in entry.bullets:
        for tag in bullet.skills:
            collector.collect(
                tag, SkillEvidence(SkillEvidenceSource.EXPERIENCE, label, bullet.text)
            )


def _collect_project_tags(collector: _SkillCollector, project: ProjectEntry) -> None:
    for tag in project.technologies:
        collector.collect(
            tag,
            SkillEvidence(SkillEvidenceSource.PROJECT, project.title, project.summary),
        )


def _collect_tags(
    collector: _SkillCollector,
    experience: tuple[ExperienceEntry, ...],
    projects: tuple[ProjectEntry, ...],
) -> None:
    for entry in experience:
        _collect_entry_tags(collector, entry)
    for project in projects:
        _collect_project_tags(collector, project)


def _derived_groups(
    evidence_by_key: dict[str, list[SkillEvidence]],
    catalog: Mapping[str, TechnicalSkill],
    group_positions: Mapping[str, int],
) -> tuple[DerivedSkillGroup, ...]:
    by_category: dict[str, list[DerivedSkill]] = {}
    for key, items in evidence_by_key.items():
        skill = catalog[key]
        derived = DerivedSkill(name=skill.name, evidence=tuple(items))
        by_category.setdefault(skill.group, []).append(derived)
    # Groups missing from the catalog ordering sort last, by name.
    unknown_position = len(group_positions)
    return tuple(
        DerivedSkillGroup(
            category=category,
            items=tuple(sorted(items, key=lambda item: skill_name_key(item.name))),
        )
        for category, items in sorted(
            by_category.items(),
            key=lambda pair: (group_positions.get(pair[0], unknown_position), pair[0]),
        )
    )


def derive_skill_groups(
    experience: tuple[ExperienceEntry, ...],
    projects: tuple[ProjectEntry, ...],
    catalog: Mapping[str, TechnicalSkill],
    group_positions: Mapping[str, int],
) -> SkillsDerivation:
    """Group skill tags from resume experience/projects via the catalog.

    ``catalog`` maps :func:`skill_name_key` to the catalog row. Tags that do
    not resolve are collected into ``unmatched`` so callers can see which
    bullet/project skills still need cataloging.
    """
    collector = _SkillCollector(catalog)
    _collect_tags(collector, experience, projects)
    groups = _derived_groups(collector.evidence_by_key, catalog, group_positions)
    unmatched = tuple(sorted(collector.unmatched_names.values(), key=skill_name_key))
    return SkillsDerivation(groups=groups, unmatched=unmatched)
