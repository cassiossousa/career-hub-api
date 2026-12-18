"""Derived technical-skills section: grouped skills + evidence.

``derive_skill_groups`` scans Work Experience bullet text and Projects
summary/highlights/technologies through the deterministic catalog matcher
(:mod:`skill_text_match`) so every catalog skill that appears in the resume
text becomes a grouped Technical Skills entry backed by the text that
evidences it. See ``.agents/context/0021-technical-skills.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from job_tracker_api.domain.portfolio import (
    ExperienceEntry,
    ProjectEntry,
)
from job_tracker_api.domain.skill_text_match import (
    SkillPhraseMatcher,
    compile_skill_matcher,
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
    """Derived technical-skills section: grouped skills with evidence."""

    groups: tuple[DerivedSkillGroup, ...]


def _append_evidence(
    bucket: dict[str, list[SkillEvidence]],
    key: str,
    evidence: SkillEvidence,
) -> None:
    items = bucket.setdefault(key, [])
    if len(items) >= MAX_SKILL_EVIDENCE or evidence in items:
        return
    items.append(evidence)


@dataclass(slots=True)
class _Collector:
    """Accumulates skill evidence while scanning resume text."""

    matcher: SkillPhraseMatcher
    bucket: dict[str, list[SkillEvidence]] = field(default_factory=dict)

    def add(self, text: str, source: SkillEvidenceSource, label: str) -> None:
        """Match one text unit and credit every evidenced catalog skill."""
        for skill in self.matcher.match(text):
            key = skill_name_key(skill.name)
            _append_evidence(self.bucket, key, SkillEvidence(source, label, text))


def _project_texts(project: ProjectEntry) -> tuple[str, ...]:
    return (project.summary, *project.highlights, *project.technologies)


def _collect_experience(collector: _Collector, experience: tuple[ExperienceEntry, ...]) -> None:
    for entry in experience:
        label = f"{entry.company} — {entry.role}"
        for bullet in entry.bullets:
            collector.add(bullet.text, SkillEvidenceSource.EXPERIENCE, label)


def _collect_projects(collector: _Collector, projects: tuple[ProjectEntry, ...]) -> None:
    for project in projects:
        for text in _project_texts(project):
            if text:
                collector.add(text, SkillEvidenceSource.PROJECT, project.title)


def _collect(
    matcher: SkillPhraseMatcher,
    experience: tuple[ExperienceEntry, ...],
    projects: tuple[ProjectEntry, ...],
) -> dict[str, list[SkillEvidence]]:
    collector = _Collector(matcher=matcher)
    _collect_experience(collector, experience)
    _collect_projects(collector, projects)
    return collector.bucket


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
    """Derive grouped technical skills by scanning resume text against the catalog.

    ``catalog`` maps :func:`skill_name_key` to the catalog row. Skills are
    evidenced by Work Experience bullet text and Projects
    summary/highlights/technologies text; each evidence entry records the
    source section, its label, and the exact text that matched.
    """
    matcher = compile_skill_matcher(catalog.values())
    evidence_by_key = _collect(matcher, experience, projects)
    groups = _derived_groups(evidence_by_key, catalog, group_positions)
    return SkillsDerivation(groups=groups)
