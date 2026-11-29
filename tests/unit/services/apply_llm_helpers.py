"""Shared builders for apply LLM drafter tests."""

from __future__ import annotations

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from tests.support.fakes import job
from tests.support.fakes.builders import NOW


def _fact(key: str, *, sensitivity: FactSensitivity = FactSensitivity.NORMAL) -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.PREFERENCES,
        value=f"{key}-value",
        sensitivity=sensitivity,
        created_at=NOW,
        updated_at=NOW,
    )


def _redraft(
    drafter: ApplyCoverLetterDrafter,
    run: ApplyRun,
    fields: tuple[ApplyFormField, ...],
    answers: dict[str, ProposedAnswer],
    field_key: str | None = None,
) -> dict[str, ProposedAnswer]:
    return drafter.redraft(
        run=run, job=job(7), fields=fields, answers=answers, facts=[], field_key=field_key
    )
