"""Shared builders for apply LLM drafter tests."""

from __future__ import annotations

from collections.abc import Sequence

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
from job_tracker_api.services.apply_llm import AnswerDraftRequest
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


def _request(
    run: ApplyRun,
    fields: tuple[ApplyFormField, ...],
    answers: dict[str, ProposedAnswer],
    facts: Sequence[ProfileFact] = (),
) -> AnswerDraftRequest:
    return AnswerDraftRequest(run=run, job=job(7), fields=fields, answers=answers, facts=facts)


RedraftCase = tuple[tuple[ApplyFormField, ...], dict[str, ProposedAnswer]]


def _redraft(
    drafter: ApplyCoverLetterDrafter,
    run: ApplyRun,
    case: RedraftCase,
    field_key: str | None = None,
) -> dict[str, ProposedAnswer]:
    fields, answers = case
    return drafter.redraft(_request(run, fields, answers), field_key=field_key)
