"""Skill service: technical-skill catalog CRUD + resume derivation."""

from __future__ import annotations

from collections.abc import Mapping

from job_tracker_api.domain.resumes import ResumeNotFoundError, ResumeRepository
from job_tracker_api.domain.skill_derivation import (
    SkillsDerivation,
    derive_skill_groups,
)
from job_tracker_api.domain.skill_groups import (
    DuplicateSkillGroupError,
    SkillGroupDefinition,
    SkillGroupInUseError,
    SkillGroupLabels,
    SkillGroupNotFoundError,
    SkillGroupSummary,
)
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillNotFoundError,
    SkillPatch,
    SkillRepository,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    SkillId,
    clean_skill_group_name,
)


class SkillService:
    """Skill catalog plus derived technical-skills sections."""

    def __init__(self, skills: SkillRepository, resumes: ResumeRepository) -> None:
        self._skills = skills
        self._resumes = resumes

    def list_skills(
        self,
        *,
        group: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[TechnicalSkill], int]:
        cleaned = clean_skill_group_name(group) if group is not None else None
        return self._skills.list_all(group=cleaned, limit=limit, offset=offset)

    def list_catalog(self) -> list[TechnicalSkill]:
        """Full catalog in display order — feeds text-derived skill matching."""
        return self._skills.list_catalog()

    def get_skill(self, skill_id: SkillId) -> TechnicalSkill:
        skill = self._skills.get(skill_id)
        if skill is None:
            raise SkillNotFoundError(f"skill {skill_id} not found")
        return skill

    def create_skill(self, draft: SkillDraft) -> TechnicalSkill:
        if self._skills.get_by_name_key(skill_name_key(draft.name)) is not None:
            raise DuplicateSkillError(f"skill '{draft.name}' already exists")
        self._require_group(draft.group)
        return self._skills.add(draft)

    def _require_name_available(
        self, skill_id: SkillId, patch_name: str | None, existing_name: str
    ) -> None:
        if patch_name is None or skill_name_key(patch_name) == skill_name_key(existing_name):
            return
        clash = self._skills.get_by_name_key(skill_name_key(patch_name))
        if clash is not None and clash.id != skill_id:
            raise DuplicateSkillError(f"skill '{patch_name}' already exists")

    def update_skill(self, skill_id: SkillId, patch: SkillPatch) -> TechnicalSkill:
        existing = self.get_skill(skill_id)
        self._require_name_available(skill_id, patch.name, existing.name)
        if patch.group is not None:
            self._require_group(patch.group)
        updated = self._skills.update(skill_id, patch)
        if updated is None:
            raise SkillNotFoundError(f"skill {skill_id} not found")
        return updated

    def delete_skill(self, skill_id: SkillId) -> None:
        if not self._skills.delete(skill_id):
            raise SkillNotFoundError(f"skill {skill_id} not found")

    def list_groups(self) -> list[SkillGroupSummary]:
        counts = self._skills.group_skill_counts()
        return [
            SkillGroupSummary(
                name=group.name,
                position=group.position,
                skill_count=counts.get(group.name, 0),
                created_at=group.created_at,
                updated_at=group.updated_at,
            )
            for group in self._skills.list_groups()
        ]

    def create_group(self, name: str) -> SkillGroupSummary:
        cleaned = clean_skill_group_name(name)
        if self._skills.get_group(cleaned) is not None:
            raise DuplicateSkillGroupError(f"skill group '{cleaned}' already exists")
        group = self._skills.add_group(cleaned)
        return self._summary(group, 0)

    def rename_group(self, current_name: str, new_name: str) -> SkillGroupSummary:
        current = clean_skill_group_name(current_name)
        target = clean_skill_group_name(new_name)
        existing = self._skills.get_group(current)
        if existing is None:
            raise SkillGroupNotFoundError(f"skill group '{current}' not found")
        skill_count = self._skills.group_skill_counts().get(current, 0)
        if target == current:
            return self._summary(existing, skill_count)
        if self._skills.get_group(target) is not None:
            raise DuplicateSkillGroupError(f"skill group '{target}' already exists")
        renamed = self._skills.rename_group(current, target)
        if renamed is None:
            raise SkillGroupNotFoundError(f"skill group '{current}' not found")
        return self._summary(renamed, skill_count)

    def delete_group(self, name: str) -> None:
        cleaned = clean_skill_group_name(name)
        if self._skills.get_group(cleaned) is None:
            raise SkillGroupNotFoundError(f"skill group '{cleaned}' not found")
        if self._skills.group_skill_counts().get(cleaned, 0) > 0:
            raise SkillGroupInUseError(f"skill group '{cleaned}' still has skills")
        if not self._skills.delete_group(cleaned):
            raise SkillGroupNotFoundError(f"skill group '{cleaned}' not found")

    def list_group_labels(self) -> list[SkillGroupLabels]:
        """Every skill group with its stored labels (empty when unset)."""
        stored = {entry.group: entry for entry in self._skills.list_group_labels()}
        return [
            stored.get(group.name, SkillGroupLabels(group=group.name))
            for group in self._skills.list_groups()
        ]

    def replace_group_labels(self, group: str, labels: Mapping[str, str]) -> SkillGroupLabels:
        cleaned = clean_skill_group_name(group)
        if self._skills.get_group(cleaned) is None:
            raise SkillGroupNotFoundError(f"skill group '{cleaned}' not found")
        return self._skills.replace_group_labels(SkillGroupLabels(group=cleaned, labels=labels))

    def derive_for_application(self, application_id: ApplicationId) -> SkillsDerivation:
        """Derive the grouped technical-skills section from the app's resume."""
        resume = self._resumes.get_by_application(application_id)
        if resume is None:
            raise ResumeNotFoundError(f"application {application_id} has no resume")
        catalog = {skill_name_key(skill.name): skill for skill in self._skills.list_catalog()}
        positions = {group.name: group.position for group in self._skills.list_groups()}
        content = resume.content
        return derive_skill_groups(content.experience, content.projects, catalog, positions)

    def _require_group(self, name: str) -> None:
        if self._skills.get_group(name) is None:
            raise DomainValidationError(f"unknown skill group '{name}'")

    @staticmethod
    def _summary(group: SkillGroupDefinition, skill_count: int) -> SkillGroupSummary:
        return SkillGroupSummary(
            name=group.name,
            position=group.position,
            skill_count=skill_count,
            created_at=group.created_at,
            updated_at=group.updated_at,
        )
