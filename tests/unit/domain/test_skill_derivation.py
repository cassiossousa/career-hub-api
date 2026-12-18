"""Unit tests for derive_skill_groups — text-scan evidence grouping."""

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
            _skill("React", "frontend", 1),
            _skill("PostgreSQL", "databases", 2),
        )
        experience = (
            _experience(
                ExperienceBullet(text="Built the dashboard in React"),
                ExperienceBullet(text="Modeled the schema in PostgreSQL"),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)

        assert len(result.groups) == 2
        frontend = next(g for g in result.groups if g.category == "frontend")
        assert frontend.items[0].name == "React"
        evidence = frontend.items[0].evidence[0]
        assert evidence.source is SkillEvidenceSource.EXPERIENCE
        assert evidence.label == "Acme — Engineer"
        assert evidence.text == "Built the dashboard in React"

    def test_project_text_counts_as_evidence(self) -> None:
        catalog = _catalog(_skill("FastAPI", "backend", 1))
        project = ProjectEntry(
            slug="api",
            title="API Service",
            summary="REST API built with FastAPI",
            technologies=("FastAPI",),
        )
        result = derive_skill_groups((), (project,), catalog, _GROUP_POSITIONS)

        assert len(result.groups) == 1
        item = result.groups[0].items[0]
        assert item.name == "FastAPI"
        sources = {evidence.text for evidence in item.evidence}
        assert "REST API built with FastAPI" in sources
        assert "FastAPI" in sources
        assert all(evidence.source is SkillEvidenceSource.PROJECT for evidence in item.evidence)
        assert all(evidence.label == "API Service" for evidence in item.evidence)

    def test_highlights_are_scanned(self) -> None:
        catalog = _catalog(_skill("Docker", "cloud", 1))
        project = ProjectEntry(
            slug="svc",
            title="Service",
            summary="A service",
            highlights=("Containerized with Docker",),
        )
        result = derive_skill_groups((), (project,), catalog, _GROUP_POSITIONS)
        assert result.groups[0].items[0].name == "Docker"

    def test_unmatched_text_produces_no_groups(self) -> None:
        catalog = _catalog(_skill("React", "frontend", 1))
        experience = (_experience(ExperienceBullet(text="Did things with Vue and Kubernetes")),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert result.groups == ()

    def test_word_boundary_matching(self) -> None:
        catalog = _catalog(
            _skill("Java", "backend", 1),
            _skill("JavaScript", "frontend", 2),
        )
        experience = (
            _experience(
                ExperienceBullet(text="Wrote JavaScript widgets and Java services"),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        names = {item.name for group in result.groups for item in group.items}
        assert names == {"Java", "JavaScript"}

    def test_case_insensitive_match(self) -> None:
        catalog = _catalog(_skill("Node.js", "backend", 1))
        experience = (_experience(ExperienceBullet(text="Wrote services in NODE.JS")),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert result.groups[0].items[0].name == "Node.js"

    def test_evidence_dedup_and_cap(self) -> None:
        catalog = _catalog(_skill("React", "frontend", 1))
        bullets = tuple(ExperienceBullet(text=f"Bullet {i} built with React") for i in range(15))
        experience = (_experience(*bullets),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert len(result.groups[0].items[0].evidence) == 10

    def test_groups_ordered_by_position_then_name(self) -> None:
        catalog = _catalog(
            _skill("Zeta", "frontend", 1),
            _skill("Alpha", "frontend", 2),
            _skill("Redis", "databases", 3),
        )
        experience = (
            _experience(
                ExperienceBullet(text="Used Zeta, Alpha and Redis together"),
            ),
        )
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert [g.category for g in result.groups] == ["frontend", "databases"]
        names = [item.name for item in result.groups[0].items]
        assert names == ["Alpha", "Zeta"]

    def test_unknown_group_sorts_last_by_name(self) -> None:
        catalog = _catalog(
            _skill("One", "zzz-unknown", 1),
            _skill("Two", "aaa-unknown", 2),
            _skill("Three", "frontend", 3),
        )
        experience = (_experience(ExperienceBullet(text="Used One, Two and Three")),)
        result = derive_skill_groups(experience, (), catalog, _GROUP_POSITIONS)
        assert [g.category for g in result.groups] == [
            "frontend",
            "aaa-unknown",
            "zzz-unknown",
        ]

    def test_empty_inputs(self) -> None:
        result = derive_skill_groups((), (), {}, _GROUP_POSITIONS)
        assert result.groups == ()
