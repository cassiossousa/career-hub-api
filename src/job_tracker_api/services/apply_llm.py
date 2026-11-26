"""LLM answer drafting for apply runs.

One batched completion per run drafts only unanswered free-text fields;
canonical questions (work authorization, salary, demographics, …) are
never LLM-answered — they come from facts or stay blank for the human
reviewer. Every attempt, success or failure, appends an
``apply_llm_draft`` event carrying a prompt hash and token counts —
never the raw prompt. See ``docs/adr/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
    ApplicationEventRepository,
)
from job_tracker_api.domain.apply_answers import llm_candidate_fields
from job_tracker_api.domain.apply_forms import (
    ANSWER_VALUE_MAX_LENGTH,
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.profile_facts import FactSensitivity, ProfileFact

LLM_ANSWER_CONFIDENCE = 0.6
LLM_MAX_COMPLETION_TOKENS = 2000
LLM_EVENT_ERROR_MAX_LENGTH = 200
LLM_PROMPT_FACT_LIMIT = 100

_LLM_SYSTEM_PROMPT = (
    "You draft concise, truthful answers to job-application questions on "
    "behalf of the candidate. Use only the provided facts and context; "
    "never invent credentials, work authorization, salary expectations, "
    "or personal details. When the facts do not support an answer, return "
    "an empty string for that field. Respond with JSON only, in the form "
    '{"answers": {"<field key>": "<answer>"}}.'
)


def build_llm_draft_prompt(
    *,
    job_title: str,
    company: str,
    fields: Sequence[ApplyFormField],
    facts: Sequence[ProfileFact],
) -> tuple[str, str]:
    """Build the (system, user) prompt for one batched draft call.

    PII-flagged facts are never included — they must not leave the
    process for a third-party provider. Returns prompt strings only;
    callers hash them for the audit event rather than storing them raw.
    """
    payload = {
        "job": {"title": job_title, "company": company},
        "fields": [
            {
                "key": field.key,
                "label": field.label,
                "section": field.section,
                "kind": field.kind.value,
            }
            for field in fields
        ],
        "facts": [
            {"key": fact.key, "value": fact.value}
            for fact in facts
            if fact.sensitivity is not FactSensitivity.PII
        ][:LLM_PROMPT_FACT_LIMIT],
    }
    return _LLM_SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False)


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

    def draft(
        self,
        *,
        run: ApplyRun,
        job: Job,
        fields: Sequence[ApplyFormField],
        answers: dict[str, ProposedAnswer],
        facts: Sequence[ProfileFact],
    ) -> dict[str, ProposedAnswer]:
        """Return ``answers`` plus AI drafts for eligible unanswered fields."""
        candidates = llm_candidate_fields(fields, answers.keys())
        if not candidates:
            return answers
        if self._monthly_token_budget <= 0 or self._budget_exhausted():
            self._record(
                run,
                prompt_sha256="",
                tokens_in=0,
                tokens_out=0,
                drafted=0,
                error="monthly token budget exhausted",
            )
            return answers
        system, user = build_llm_draft_prompt(
            job_title=job.title, company=job.company, fields=candidates, facts=facts
        )
        prompt_sha256 = hashlib.sha256(user.encode("utf-8")).hexdigest()
        try:
            completion = self._llm.complete(
                system=system, user=user, max_tokens=LLM_MAX_COMPLETION_TOKENS
            )
        except Exception as exc:  # drafting must never sink the run
            self._record(
                run,
                prompt_sha256=prompt_sha256,
                tokens_in=0,
                tokens_out=0,
                drafted=0,
                error=str(exc)[:LLM_EVENT_ERROR_MAX_LENGTH],
            )
            return answers
        drafted = self._parse(completion.text, candidates)
        merged = dict(answers)
        merged.update(drafted)
        self._record(
            run,
            prompt_sha256=prompt_sha256,
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            drafted=len(drafted),
        )
        return merged

    def _budget_exhausted(self) -> bool:
        return self._events.llm_tokens_since(_month_start()) >= self._monthly_token_budget

    @staticmethod
    def _parse(text: str, candidates: tuple[ApplyFormField, ...]) -> dict[str, ProposedAnswer]:
        """Extract ``{"answers": {key: value}}``; ignore anything else."""
        try:
            data: object = json.loads(text)
        except ValueError:
            return {}
        if not isinstance(data, dict):
            return {}
        raw = data.get("answers")
        if not isinstance(raw, dict):
            return {}
        wanted = {field.key for field in candidates}
        parsed: dict[str, ProposedAnswer] = {}
        for key, value in raw.items():
            if key not in wanted or not isinstance(value, str):
                continue
            cleaned = value.strip()[:ANSWER_VALUE_MAX_LENGTH]
            if cleaned:
                parsed[key] = ProposedAnswer(cleaned, ApplyAnswerSource.AI, LLM_ANSWER_CONFIDENCE)
        return parsed

    def _record(
        self,
        run: ApplyRun,
        *,
        prompt_sha256: str,
        tokens_in: int,
        tokens_out: int,
        drafted: int,
        error: str | None = None,
    ) -> None:
        payload: dict[str, object] = {
            "run_id": int(run.id),
            "model": self._model,
            "prompt_sha256": prompt_sha256,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "drafted": drafted,
        }
        if error is not None:
            payload["error"] = error
        self._events.add(
            ApplicationEventDraft(
                application_id=run.application_id,
                kind=ApplicationEventKind.APPLY_LLM_DRAFT,
                payload=payload,
            )
        )
