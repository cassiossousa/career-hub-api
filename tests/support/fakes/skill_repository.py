"""In-memory SkillRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.skill_groups import (
    SkillGroupDefinition,
    SkillGroupLabels,
)
from job_tracker_api.domain.skills import (
    SkillDraft,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId
from tests.support.fakes.builders import NOW

# Mirrors the 0011 baseline seed: the six legacy SkillCategory groups in order.
# Migration 0013's ai-tools seed is opt-in per test, not part of the default catalog.
DEFAULT_GROUPS: tuple[tuple[str, int], ...] = (
    ("frontend", 0),
    ("backend", 1),
    ("databases", 2),
    ("distributed", 3),
    ("cloud", 4),
    ("testing", 5),
)


class FakeSkillRepository:
    def __init__(self) -> None:
        self.skills: list[TechnicalSkill] = []
        self.groups: list[SkillGroupDefinition] = [
            SkillGroupDefinition(name=name, position=position, created_at=NOW, updated_at=NOW)
            for name, position in DEFAULT_GROUPS
        ]
        self.group_labels: dict[str, SkillGroupLabels] = {}
        self._next_id = 1

    def list_all(
        self,
        *,
        group: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        rows = sorted(self.skills, key=lambda s: (skill_name_key(s.name), s.id))
        if group is not None:
            rows = [s for s in rows if s.group == group]
        return rows[offset : offset + limit], len(rows)

    def list_catalog(self) -> list[TechnicalSkill]:
        return sorted(self.skills, key=lambda s: (skill_name_key(s.name), s.id))

    def get(self, skill_id: SkillId) -> TechnicalSkill | None:
        return next((s for s in self.skills if s.id == skill_id), None)

    def get_by_name_key(self, name_key: str) -> TechnicalSkill | None:
        return next((s for s in self.skills if skill_name_key(s.name) == name_key), None)

    def add(self, draft: SkillDraft) -> TechnicalSkill:
        self._next_id += 1
        skill = TechnicalSkill(
            id=SkillId(self._next_id),
            name=draft.name,
            group=draft.group,
            created_at=NOW,
            updated_at=NOW,
            labels=draft.labels,
        )
        self.skills.append(skill)
        return skill

    def update(self, skill_id: SkillId, patch: SkillPatch) -> TechnicalSkill | None:
        skill = self.get(skill_id)
        if skill is None:
            return None
        updated = replace(
            skill,
            name=skill.name if patch.name is None else patch.name,
            group=skill.group if patch.group is None else patch.group,
            labels=skill.labels if patch.labels is None else patch.labels,
            updated_at=NOW,
        )
        self.skills = [updated if s.id == skill_id else s for s in self.skills]
        return updated

    def delete(self, skill_id: SkillId) -> bool:
        before = len(self.skills)
        self.skills = [s for s in self.skills if s.id != skill_id]
        return len(self.skills) < before

    def list_groups(self) -> list[SkillGroupDefinition]:
        return sorted(self.groups, key=lambda g: (g.position, g.name))

    def get_group(self, name: str) -> SkillGroupDefinition | None:
        return next((g for g in self.groups if g.name == name), None)

    def group_skill_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for skill in self.skills:
            counts[skill.group] = counts.get(skill.group, 0) + 1
        return counts

    def add_group(self, name: str) -> SkillGroupDefinition:
        position = max((g.position for g in self.groups), default=-1) + 1
        group = SkillGroupDefinition(name=name, position=position, created_at=NOW, updated_at=NOW)
        self.groups.append(group)
        return group

    def rename_group(self, current_name: str, new_name: str) -> SkillGroupDefinition | None:
        group = self.get_group(current_name)
        if group is None:
            return None
        renamed = replace(group, name=new_name, updated_at=NOW)
        self.groups = [renamed if g.name == current_name else g for g in self.groups]
        # Mirror ON UPDATE CASCADE: skills and labels follow the new slug.
        self.skills = [
            replace(s, group=new_name) if s.group == current_name else s for s in self.skills
        ]
        if current_name in self.group_labels:
            self.group_labels[new_name] = replace(
                self.group_labels.pop(current_name), group=new_name
            )
        return renamed

    def delete_group(self, name: str) -> bool:
        group = self.get_group(name)
        if group is None:
            return False
        self.groups = [g for g in self.groups if g.name != name]
        self.group_labels.pop(name, None)
        return True

    def list_group_labels(self) -> list[SkillGroupLabels]:
        return [self.group_labels[group] for group in sorted(self.group_labels)]

    def replace_group_labels(self, entry: SkillGroupLabels) -> SkillGroupLabels:
        self.group_labels[entry.group] = entry
        return entry
