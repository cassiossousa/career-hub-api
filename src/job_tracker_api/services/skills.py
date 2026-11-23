"""Skill service: technical-skill catalog CRUD + resume derivation."""

from __future__ import annotations

from collections.abc import Mapping

from job_tracker_api.domain.portfolio import SkillCategory
from job_tracker_api.domain.resumes import ResumeNotFoundError, ResumeRepository
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillGroupLabels,
    SkillNotFoundError,
    SkillPatch,
    SkillRepository,
    SkillsDerivation,
    TechnicalSkill,
    derive_skill_groups,
    skill_name_key,
)
from job_tracker_api.domain.validation import ApplicationId, SkillId


class SkillService:
    """Skill catalog plus derived technical-skills sections."""

    def __init__(self, skills: SkillRepository, resumes: ResumeRepository) -> None:
        self._skills = skills
        self._resumes = resumes

    def list_skills(
        self,
        *,
        group: SkillCategory | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        return self._skills.list_all(group=group, limit=limit, offset=offset)

    def get_skill(self, skill_id: SkillId) -> TechnicalSkill:
        skill = self._skills.get(skill_id)
        if skill is None:
            raise SkillNotFoundError(f"skill {skill_id} not found")
        return skill

    def create_skill(self, draft: SkillDraft) -> TechnicalSkill:
        if self._skills.get_by_name_key(skill_name_key(draft.name)) is not None:
            raise DuplicateSkillError(f"skill '{draft.name}' already exists")
        return self._skills.add(draft)

    def update_skill(self, skill_id: SkillId, patch: SkillPatch) -> TechnicalSkill:
        existing = self.get_skill(skill_id)
        if patch.name is not None and skill_name_key(patch.name) != skill_name_key(existing.name):
            clash = self._skills.get_by_name_key(skill_name_key(patch.name))
            if clash is not None and clash.id != skill_id:
                raise DuplicateSkillError(f"skill '{patch.name}' already exists")
        updated = self._skills.update(skill_id, patch)
        if updated is None:
            raise SkillNotFoundError(f"skill {skill_id} not found")
        return updated

    def delete_skill(self, skill_id: SkillId) -> None:
        if not self._skills.delete(skill_id):
            raise SkillNotFoundError(f"skill {skill_id} not found")

    def list_group_labels(self) -> list[SkillGroupLabels]:
        """Every ``SkillCategory`` with its stored labels (empty when unset)."""
        stored = {entry.group: entry for entry in self._skills.list_group_labels()}
        return [
            stored.get(category, SkillGroupLabels(group=category)) for category in SkillCategory
        ]

    def replace_group_labels(
        self, group: SkillCategory, labels: Mapping[str, str]
    ) -> SkillGroupLabels:
        return self._skills.replace_group_labels(SkillGroupLabels(group=group, labels=labels))

    def derive_for_application(self, application_id: ApplicationId) -> SkillsDerivation:
        """Derive the grouped technical-skills section from the app's resume."""
        resume = self._resumes.get_by_application(application_id)
        if resume is None:
            raise ResumeNotFoundError(f"application {application_id} has no resume")
        catalog = {skill_name_key(skill.name): skill for skill in self._skills.list_catalog()}
        content = resume.content
        return derive_skill_groups(content.experience, content.projects, catalog)
