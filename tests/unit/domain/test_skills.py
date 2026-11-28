"""Unit tests for the technical-skill catalog domain and derivation."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    ProjectEntry,
)
from job_tracker_api.domain.skill_groups import (
    SkillGroupDefinition,
    SkillGroupLabels,
)
from job_tracker_api.domain.skills import (
    DuplicateSkillError,
    SkillDraft,
    SkillEvidenceSource,
    SkillPatch,
    TechnicalSkill,
    derive_skill_groups,
    skill_name_key,
)
from job_tracker_api.domain.validation import (
    SKILL_GROUP_NAME_MAX_LENGTH,
    DomainValidationError,
    SkillId,
    clean_skill_group_name,
)
from tests.support.fakes.builders import NOW

_GROUP_POSITIONS = {"frontend": 0, "backend": 1, "databases": 2}


def _skill(name: str, group: str, skill_id: int = 1) -> TechnicalSkill:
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


class TestCleanSkillGroupName:
    def test_normalizes_case_and_whitespace(self) -> None:
        assert clean_skill_group_name("  Frontend  ") == "frontend"
        assert clean_skill_group_name("Data-Engineering") == "data-engineering"

    def test_rejects_non_slug(self) -> None:
        for bad in ("not a group", "Under_score", "-lead", "trail-", "a" * 51, ""):
            with pytest.raises(DomainValidationError):
                clean_skill_group_name(bad)

    def test_accepts_max_length_slug(self) -> None:
        name = "a" * SKILL_GROUP_NAME_MAX_LENGTH
        assert clean_skill_group_name(name) == name


class TestSkillNameKey:
    def test_normalizes_case_and_whitespace(self) -> None:
        assert skill_name_key("  React   Native ") == "react native"
        assert skill_name_key("Node.js") == "node.js"


class TestSkillDraft:
    def test_valid(self) -> None:
        draft = SkillDraft(name="  React  ", group=" Frontend ")
        assert draft.name == "React"
        assert draft.group == "frontend"

    def test_blank_name_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="   ", group="frontend")

    def test_malformed_group_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="x", group="Not A Group")

    def test_name_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(name="x" * 101, group="frontend")


class TestSkillPatch:
    def test_partial_update(self) -> None:
        patch = SkillPatch(group="backend")
        assert patch.name is None
        assert patch.group == "backend"


class TestSkillGroupDefinition:
    def test_cleans_name_and_orders(self) -> None:
        group = SkillGroupDefinition(name=" Frontend ", position=0, created_at=NOW, updated_at=NOW)
        assert group.name == "frontend"

    def test_negative_position_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillGroupDefinition(name="frontend", position=-1, created_at=NOW, updated_at=NOW)


class TestLabels:
    def test_draft_accepts_and_cleans_labels(self) -> None:
        draft = SkillDraft(
            name="react",
            group="frontend",
            labels={"en": "  React  ", "pt-BR": "React", "fr": "   "},
        )
        assert draft.labels == {"en": "React", "pt-BR": "React"}

    def test_patch_labels_none_means_unchanged(self) -> None:
        assert SkillPatch(name="x").labels is None
        patch = SkillPatch(labels={"en": "React"})
        assert patch.labels == {"en": "React"}

    def test_skill_and_group_entities_clean_labels(self) -> None:
        skill = _skill("react", "frontend")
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
        group = SkillGroupLabels(group=" Frontend ", labels={"pt-BR": "Front-end"})
        assert group.group == "frontend"
        assert dict(group.labels) == {"pt-BR": "Front-end"}

    def test_invalid_locale_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillDraft(
                name="react",
                group="frontend",
                labels={"not a locale!": "x"},
            )

    def test_label_too_long_rejected(self) -> None:
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group="frontend", labels={"en": "x" * 101})

    def test_too_many_locales_rejected(self) -> None:
        labels = {f"{chr(97 + i // 26)}{chr(97 + i % 26)}": "x" for i in range(21)}
        with pytest.raises(DomainValidationError):
            SkillGroupLabels(group="frontend", labels=labels)


class TestDeriveSkillGroups:
    def test_groups_skills_by_category_with_evidence(self) -> None:
        catalog = _catalog(
            _skill("react", "frontend", 1),
            _skill("postgres", "databases", 2),
        )
        experience = (
            _experience(
                ExperienceBullet(text="Built the dashboard", skills=("React",)),
                ExperienceBullet(text="Modeled the schema", skills=("postgres",)),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)

        assert len(result.groups) == 2
        frontend = next(g for g in result.groups if g.category == "frontend")
        assert frontend.items[0].name == "react"
        evidence = frontend.items[0].evidence[0]
        assert evidence.source is SkillEvidenceSource.EXPERIENCE
        assert evidence.label == "Acme — Engineer"
        assert evidence.text == "Built the dashboard"
        assert result.unmatched == ()

    def test_project_technologies_count_as_evidence(self) -> None:
        catalog = _catalog(_skill("fastapi", "backend", 1))
        project = ProjectEntry(
            slug="api",
            title="API Service",
            summary="REST API",
            technologies=("FastAPI",),
        )
        result = derive_skill_groups((), (project,), catalog, _GROUP_POSITIONS)

        assert len(result.groups) == 1
        item = result.groups[0].items[0]
        assert item.name == "fastapi"
        assert item.evidence[0].source is SkillEvidenceSource.PROJECT
        assert item.evidence[0].label == "API Service"

    def test_unmatched_tags_are_reported_sorted(self) -> None:
        catalog = _catalog(_skill("react", "frontend", 1))
        experience = (
            _experience(
                ExperienceBullet(text="Did things", skills=("Vue", "Kubernetes", "vue")),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)

        assert result.groups == ()
        assert result.unmatched == ("Kubernetes", "Vue")

    def test_case_insensitive_catalog_match(self) -> None:
        catalog = _catalog(_skill("Node.js", "backend", 1))
        experience = (_experience(ExperienceBullet(text="Wrote services", skills=("node.js",))),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert result.groups[0].items[0].name == "Node.js"

    def test_evidence_dedup_and_cap(self) -> None:
        catalog = _catalog(_skill("react", "frontend", 1))
        bullets = tuple(ExperienceBullet(text=f"Bullet {i}", skills=("react",)) for i in range(15))
        experience = (_experience(*bullets),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert len(result.groups[0].items[0].evidence) == 10

    def test_groups_ordered_by_position_then_name(self) -> None:
        catalog = _catalog(
            _skill("zeta", "frontend", 1),
            _skill("alpha", "frontend", 2),
            _skill("redis", "databases", 3),
        )
        experience = (
            _experience(
                ExperienceBullet(text="b", skills=("zeta", "alpha", "redis")),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert [g.category for g in result.groups] == ["frontend", "databases"]
        names = [item.name for item in result.groups[0].items]
        assert names == ["alpha", "zeta"]

    def test_unknown_group_sorts_last_by_name(self) -> None:
        catalog = _catalog(
            _skill("one", "zzz-unknown", 1),
            _skill("two", "aaa-unknown", 2),
            _skill("three", "frontend", 3),
        )
        experience = (_experience(ExperienceBullet(text="b", skills=("one", "two", "three"))),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert [g.category for g in result.groups] == [
            "frontend",
            "aaa-unknown",
            "zzz-unknown",
        ]

    def test_empty_inputs(self) -> None:
        result = derive_skill_groups((), (), {}, _GROUP_POSITIONS)
        assert result.groups == ()
        assert result.unmatched == ()


class TestErrors:
    def test_duplicate_skill_is_conflict(self) -> None:
        assert issubclass(DuplicateSkillError, ValueError)
