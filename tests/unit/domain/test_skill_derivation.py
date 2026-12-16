"""Unit tests for derive_skill_groups — evidence grouping and ordering."""

from __future__ import annotations

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ProjectEntry,
)
from job_tracker_api.domain.skill_derivation import (
    SkillEvidenceSource,
    derive_skill_groups,
)

from .skill_fixtures import (
    _catalog,
    _experience,
    _skill,
)

_GROUP_POSITIONS = {"frontend": 0, "backend": 1, "databases": 2}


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
