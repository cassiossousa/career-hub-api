"""Shared builders for skill domain tests."""

from __future__ import annotations

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
)
from job_tracker_api.domain.skills import (
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import SkillId
from tests.support.fakes.builders import NOW


def _skill(
    name: str,
    group: str,
    skill_id: int = 1,
    labels: dict[str, str] | None = None,
) -> TechnicalSkill:
    return TechnicalSkill(
        id=SkillId(skill_id),
        name=name,
        group=group,
        created_at=NOW,
        updated_at=NOW,
        labels=labels or {},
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
