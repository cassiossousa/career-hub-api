"""Unit tests for the technical-skill catalog domain and derivation."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    ProjectEntry,
    SkillCategory,
)
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillEvidenceSource,
    SkillGroupLabels,
    SkillPatch,
    TechnicalSkill,
    derive_skill_groups,
    skill_name_key,
)
from job_tracker_api.domain.validation import DomainValidationError, SkillId
from tests.support.fakes.builders import NOW


def _skill(name: str, group: SkillCategory, skill_id: int = 1) -> TechnicalSkill:
    return TechnicalSkill(
        id=SkillId(skill_id),
        name=name,
        group=group,
        created_at=NOW,
        updated_at=NOW,
    )


def _catalog(*skills: TechnicalSkill) -> dict[str, TechnicalSkill]:
    return {skill_name_key(skill.name): skill for skill in skills}


def _experience(*bullets: ExperienceBullet) -> ExperienceEntry:
    return ExperienceEntry(
        company="Acme",
        role="Engineer",
        location=None,
        start="2023-01",
        end=None,
        bullets=bullets,
    )


class TestSkillNameKey:
    def test_normalizes_case_and_whitespace(self) -> None:
        assert skill_name_key("  React   Native ") == "react native"
        assert skill_name_key("Node.js") == "node.js"


class TestSkillDraft:
    def test_valid(self) -> None:
        draft = SkillDraft(name="  React  ", group=SkillCategory.FRONTEND)
        assert draft.name == "React"
        assert draft.group is SkillCategory.FRONTEND

    def test_blank_name_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="   ", group=SkillCategory.FRONTEND)

    def test_unknown_group_rejected(self) -> None:
        with pytest.raises(ValueError, match="not a valid"):
            SkillCategory("not-a-group")

    def test_name_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="x" * 101, group=SkillCategory.FRONTEND)


class TestSkillPatch:
    def test_partial_update(self) -> None:
        patch = SkillPatch(group=SkillCategory.BACKEND)
        assert patch.name is None
        assert patch.group is SkillCategory.BACKEND


class TestLabels:
    def test_draft_accepts_and_cleans_labels(self) -> None:
        draft = SkillDraft(
            name="react",
            group=SkillCategory.FRONTEND,
            labels={"en": "  React  ", "pt-BR": "React", "fr": "   "},
        )
        assert draft.labels == {"en": "React", "pt-BR": "React"}

    def test_patch_labels_none_means_unchanged(self) -> None:
        assert SkillPatch(name="x").labels is None
        patch = SkillPatch(labels={"en": "React"})
        assert patch.labels == {"en": "React"}

    def test_skill_and_group_entities_clean_labels(self) -> None:
        skill = _skill("react", SkillCategory.FRONTEND)
        assert dict(skill.labels) == {}
        labeled = TechnicalSkill(
            id=skill.id,
            name=skill.name,
            group=skill.group,
            created_at=NOW,
            updated_at=NOW,
            labels={"en": "React", "de": ""},
        )
        assert dict(labeled.labels) == {"en": "React"}
        group = SkillGroupLabels(group=SkillCategory.FRONTEND, labels={"pt-BR": "Front-end"})
        assert group.group is SkillCategory.FRONTEND
        assert dict(group.labels) == {"pt-BR": "Front-end"}

    def test_invalid_locale_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(
                name="react",
                group=SkillCategory.FRONTEND,
                labels={"not a locale!": "x"},
            )

    def test_label_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group=SkillCategory.FRONTEND, labels={"en": "x" * 101})

    def test_too_many_locales_rejected(self) -> None:
        labels = {f"{chr(97 + i // 26)}{chr(97 + i % 26)}": "x" for i in range(21)}
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group=SkillCategory.FRONTEND, labels=labels)


class TestDeriveSkillGroups:
    def test_groups_skills_by_category_with_evidence(self) -> None:
        catalog = _catalog(
            _skill("react", SkillCategory.FRONTEND, 1),
            _skill("postgres", SkillCategory.DATABASES, 2),
        )
        experience = (
            _experience(
                ExperienceBullet(text="Built the dashboard", skills=("React",)),
                ExperienceBullet(text="Modeled the schema", skills=("postgres",)),
            ),
        )
        result = derive_skill_groups(experience, (), catalog)

        assert len(result.groups) == 2
        frontend = next(g for g in result.groups if g.category is SkillCategory.FRONTEND)
        assert frontend.items[0].name == "react"
        evidence = frontend.items[0].evidence[0]
        assert evidence.source is SkillEvidenceSource.EXPERIENCE
        assert evidence.label == "Acme — Engineer"
        assert evidence.text == "Built the dashboard"
        assert result.unmatched == ()

    def test_project_technologies_count_as_evidence(self) -> None:
        catalog = _catalog(_skill("fastapi", SkillCategory.BACKEND, 1))
        project = ProjectEntry(
            slug="api",
            title="API Service",
            summary="REST API",
            technologies=("FastAPI",),
        )
        result = derive_skill_groups((), (project,), catalog)

        assert len(result.groups) == 1
        item = result.groups[0].items[0]
        assert item.name == "fastapi"
        assert item.evidence[0].source is SkillEvidenceSource.PROJECT
        assert item.evidence[0].label == "API Service"

    def test_unmatched_tags_are_reported_sorted(self) -> None:
        catalog = _catalog(_skill("react", SkillCategory.FRONTEND, 1))
        experience = (
            _experience(
                ExperienceBullet(text="Did things", skills=("Vue", "Kubernetes", "vue")),
            ),
        )
        result = derive_skill_groups(experience, (), catalog)

        assert result.groups == ()
        assert result.unmatched == ("Kubernetes", "Vue")

    def test_case_insensitive_catalog_match(self) -> None:
        catalog = _catalog(_skill("Node.js", SkillCategory.BACKEND, 1))
        experience = (_experience(ExperienceBullet(text="Wrote services", skills=("node.js",))),)
        result = derive_skill_groups(experience, (), catalog)
        assert result.groups[0].items[0].name == "Node.js"

    def test_evidence_dedup_and_cap(self) -> None:
        catalog = _catalog(_skill("react", SkillCategory.FRONTEND, 1))
        bullets = tuple(ExperienceBullet(text=f"Bullet {i}", skills=("react",)) for i in range(15))
        experience = (_experience(*bullets),)
        result = derive_skill_groups(experience, (), catalog)
        assert len(result.groups[0].items[0].evidence) == 10

    def test_groups_ordered_by_category_then_name(self) -> None:
        catalog = _catalog(
            _skill("zeta", SkillCategory.FRONTEND, 1),
            _skill("alpha", SkillCategory.FRONTEND, 2),
            _skill("redis", SkillCategory.DATABASES, 3),
        )
        experience = (
            _experience(
                ExperienceBullet(text="b", skills=("zeta", "alpha", "redis")),
            ),
        )
        result = derive_skill_groups(experience, (), catalog)
        assert [g.category for g in result.groups] == [
            SkillCategory.FRONTEND,
            SkillCategory.DATABASES,
        ]
        names = [item.name for item in result.groups[0].items]
        assert names == ["alpha", "zeta"]

    def test_empty_inputs(self) -> None:
        result = derive_skill_groups((), (), {})
        assert result.groups == ()
        assert result.unmatched == ()


class TestErrors:
    def test_duplicate_skill_is_conflict(self) -> None:
        assert issubclass(DuplicateSkillError, ValueError)
