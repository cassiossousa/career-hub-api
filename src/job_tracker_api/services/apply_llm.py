"""LLM drafting for apply runs: free-text answers.

One batched completion per run drafts only unanswered free-text fields;
canonical questions (work authorization, salary, demographics, …) are
never LLM-answered — they come from facts or stay blank for the human
reviewer. ``redraft`` replays the same completion for runs awaiting
review, replacing only ``ai``-sourced answers. Cover-letter drafting
lives in ``services/apply_llm_cover.py``. Every attempt, success or
failure, appends an ``apply_llm_draft`` event carrying a prompt hash and
token counts — never the raw prompt. See
``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_answers import llm_candidate_fields
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.llm import LlmCompletion, LlmGateway
from job_tracker_api.domain.profile_facts import ProfileFact
from job_tracker_api.services.apply_llm_parse import parse_answer_drafts
from job_tracker_api.services.apply_llm_prompts import build_llm_draft_prompt

LLM_MAX_COMPLETION_TOKENS = 2000
LLM_EVENT_ERROR_MAX_LENGTH = 200


@dataclass(frozen=True, slots=True)
class AnswerDraftRequest:
    """Inputs shared by ``draft``/``redraft`` and cover-letter drafting."""

    run: ApplyRun
    job: Job
    fields: Sequence[ApplyFormField]
    answers: dict[str, ProposedAnswer]
    facts: Sequence[ProfileFact]


@dataclass(frozen=True, slots=True)
class DraftAudit:
    """Audit fields for one ``apply_llm_draft`` event."""

    prompt_sha256: str
    tokens_in: int
    tokens_out: int
    drafted: int
    error: str | None = None
    target: str = "answers"


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


class ApplyAnswerDrafter:
    """Drafts free-text answers via ``LlmGateway`` under a token budget."""

    def __init__(
        self,
        llm: LlmGateway,
        events: ApplicationEventRepository,
        *,
        model: str,
        monthly_token_budget: int,
    ) -> None:
        self._llm = llm
        self._events = events
        self._model = model
        self._monthly_token_budget = monthly_token_budget

    def draft(self, request: AnswerDraftRequest) -> dict[str, ProposedAnswer]:
        """Return ``request.answers`` plus AI drafts for eligible unanswered fields."""
        candidates = llm_candidate_fields(request.fields, request.answers.keys())
        if not candidates:
            return request.answers
        drafted = self._draft_candidates(request, candidates)
        if drafted is None:
            return request.answers
        return {**request.answers, **drafted}

    def redraft(
        self, request: AnswerDraftRequest, *, field_key: str | None = None
    ) -> dict[str, ProposedAnswer]:
        """Re-draft AI answers for a run awaiting review.

        Only ``ai``/``none``-sourced answers on LLM-eligible fields are
        replaced — fact, resume, manual, and cover-letter answers are
        never touched. Previous AI drafts on candidate fields are dropped
        wholesale, so fields the model omits lose their draft rather than
        keeping a stale one. ``field_key`` narrows the redraft to a single
        field; unknown or ineligible keys leave ``answers`` unchanged.
        Returns ``answers`` unchanged when drafting is impossible or fails.
        """
        candidates = self._redraft_candidates(request, field_key)
        if not candidates:
            return request.answers
        drafted = self._draft_candidates(request, candidates)
        if drafted is None:
            return request.answers
        merged = dict(request.answers)
        for field in candidates:
            merged.pop(field.key, None)
        merged.update(drafted)
        return merged

    def _redraft_candidates(
        self, request: AnswerDraftRequest, field_key: str | None
    ) -> tuple[ApplyFormField, ...]:
        protected = {
            key
            for key, answer in request.answers.items()
            if answer.source not in (ApplyAnswerSource.AI, ApplyAnswerSource.NONE)
        }
        candidates = llm_candidate_fields(request.fields, protected)
        if field_key is None:
            return candidates
        return tuple(field for field in candidates if field.key == field_key)

    def _draft_candidates(
        self,
        request: AnswerDraftRequest,
        candidates: tuple[ApplyFormField, ...],
    ) -> dict[str, ProposedAnswer] | None:
        """One batched completion; ``None`` when drafting is impossible."""
        system, user = build_llm_draft_prompt(
            job_title=request.job.title,
            company=request.job.company,
            fields=candidates,
            facts=request.facts,
        )
        result = self._completion(
            request.run,
            prompt=(system, user),
            max_tokens=LLM_MAX_COMPLETION_TOKENS,
            target="answers",
        )
        if result is None:
            return None
        completion, prompt_sha256 = result
        drafted = parse_answer_drafts(completion.text, candidates)
        self._record(
            request.run,
            DraftAudit(
                prompt_sha256=prompt_sha256,
                tokens_in=completion.tokens_in,
                tokens_out=completion.tokens_out,
                drafted=len(drafted),
            ),
        )
        return drafted

    def _completion(
        self,
        run: ApplyRun,
        *,
        prompt: tuple[str, str],
        max_tokens: int,
        target: str,
    ) -> tuple[LlmCompletion, str] | None:
        """Run one completion under the monthly budget.

        Returns ``(completion, prompt_sha256)``; ``None`` when the budget
        is exhausted or the call fails — both audited via ``_record``.
        """
        if self._monthly_token_budget <= 0 or self._budget_exhausted():
            self._record(
                run,
                DraftAudit(
                    prompt_sha256="",
                    tokens_in=0,
                    tokens_out=0,
                    drafted=0,
                    error="monthly token budget exhausted",
                    target=target,
                ),
            )
            return None
        system, user = prompt
        prompt_sha256 = hashlib.sha256(user.encode("utf-8")).hexdigest()
        try:
            completion = self._llm.complete(system=system, user=user, max_tokens=max_tokens)
        except Exception as exc:  # drafting must never sink the run
            self._record(
                run,
                DraftAudit(
                    prompt_sha256=prompt_sha256,
                    tokens_in=0,
                    tokens_out=0,
                    drafted=0,
                    error=str(exc)[:LLM_EVENT_ERROR_MAX_LENGTH],
                    target=target,
                ),
            )
            return None
        return completion, prompt_sha256

    def _budget_exhausted(self) -> bool:
        return self._events.llm_tokens_since(_month_start()) >= self._monthly_token_budget

    def _record(self, run: ApplyRun, audit: DraftAudit) -> None:
        payload: dict[str, object] = {
            "run_id": int(run.id),
            "model": self._model,
            "target": audit.target,
            "prompt_sha256": audit.prompt_sha256,
            "tokens_in": audit.tokens_in,
            "tokens_out": audit.tokens_out,
            "drafted": audit.drafted,
        }
        if audit.error is not None:
            payload["error"] = audit.error
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_LLM_DRAFT,
                payload=payload,
            )
        )
