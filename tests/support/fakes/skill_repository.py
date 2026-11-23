"""In-memory SkillRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.skills import (
    SkillDraft,
    SkillGroupLabels,
    SkillPatch,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId
from tests.support.fakes.builders import NOW


class FakeSkillRepository:
    def __init__(self) -> None:
        self.skills: list[TechnicalSkill] = []
        self.group_labels: dict[SkillCategory, SkillGroupLabels] = {}
        self._next_id = 1

    def list_all(
        self,
        *,
        group: SkillCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        rows = sorted(self.skills, key=lambda s: (skill_name_key(s.name), s.id))
        if group is not None:
            rows = [s for s in rows if s.group is group]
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

    def list_group_labels(self) -> list[SkillGroupLabels]:
        return [self.group_labels[group] for group in SkillCategory if group in self.group_labels]

    def replace_group_labels(self, entry: SkillGroupLabels) -> SkillGroupLabels:
        self.group_labels[entry.group] = entry
        return entry
