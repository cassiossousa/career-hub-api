"""LLM drafting for apply runs: free-text answers + cover letters.

One batched completion per run drafts only unanswered free-text fields;
canonical questions (work authorization, salary, demographics, …) are
never LLM-answered — they come from facts or stay blank for the human
reviewer. A second completion drafts a cover letter when the form wants
one and none is persisted; the letter stays run-scoped in the artifact
preview until a human approves. Every attempt, success or failure,
appends an ``apply_llm_draft`` event carrying a prompt hash and token
counts — never the raw prompt. See ``docs/adr/0031-llm-answer-drafts.md``.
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
from job_tracker_api.domain.apply_answers import (
    is_cover_letter_upload,
    llm_candidate_fields,
)
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    resume_to_text,
)
from job_tracker_api.domain.apply_forms import (
    ANSWER_VALUE_MAX_LENGTH,
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.cover_letters import COVER_LETTER_BODY_MAX_LENGTH
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.llm import LlmGateway
from job_tracker_api.domain.profile_facts import ProfileFact
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.services.apply_llm_prompts import (
    build_cover_letter_prompt,
    build_llm_draft_prompt,
)

LLM_ANSWER_CONFIDENCE = 0.6
LLM_MAX_COMPLETION_TOKENS = 2000
LLM_COVER_LETTER_MAX_TOKENS = 1200
LLM_COVER_LETTER_MAX_CHARS = 10_000
LLM_EVENT_ERROR_MAX_LENGTH = 200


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

    def draft_cover_letter(
        self,
        *,
        run: ApplyRun,
        job: Job,
        facts: Sequence[ProfileFact],
        resume_excerpt: str,
    ) -> str | None:
        """Draft a cover letter; ``None`` on budget exhaustion or failure."""
        if self._monthly_token_budget <= 0 or self._budget_exhausted():
            self._record(
                run,
                prompt_sha256="",
                tokens_in=0,
                tokens_out=0,
                drafted=0,
                target="cover_letter",
                error="monthly token budget exhausted",
            )
            return None
        system, user = build_cover_letter_prompt(
            job_title=job.title,
            company=job.company,
            facts=facts,
            resume_excerpt=resume_excerpt,
        )
        prompt_sha256 = hashlib.sha256(user.encode("utf-8")).hexdigest()
        try:
            completion = self._llm.complete(
                system=system, user=user, max_tokens=LLM_COVER_LETTER_MAX_TOKENS
            )
        except Exception as exc:  # drafting must never sink the run
            self._record(
                run,
                prompt_sha256=prompt_sha256,
                tokens_in=0,
                tokens_out=0,
                drafted=0,
                target="cover_letter",
                error=str(exc)[:LLM_EVENT_ERROR_MAX_LENGTH],
            )
            return None
        letter = self._parse_letter(completion.text)
        self._record(
            run,
            prompt_sha256=prompt_sha256,
            tokens_in=completion.tokens_in,
            tokens_out=completion.tokens_out,
            drafted=1 if letter is not None else 0,
            target="cover_letter",
        )
        return letter

    def maybe_draft_cover_letter(
        self,
        *,
        run: ApplyRun,
        job: Job,
        fields: Sequence[ApplyFormField],
        answers: dict[str, ProposedAnswer],
        facts: Sequence[ProfileFact],
        has_cover_letter: bool,
        resume: ResumeContent | None,
    ) -> str | None:
        """Draft a cover letter when the form wants one and none exists.

        On success the unanswered cover-letter file fields are proposed
        with the ``ai`` source and the letter text is returned for the
        run's artifact preview. Mutates ``answers`` in place.
        """
        if has_cover_letter:
            return None
        wants_letter = any(
            is_cover_letter_upload(field) and field.key not in answers for field in fields
        )
        if not wants_letter:
            return None
        letter = self.draft_cover_letter(
            run=run,
            job=job,
            facts=facts,
            resume_excerpt=resume_to_text(resume) if resume is not None else "",
        )
        if letter is None:
            return None
        for field in fields:
            if is_cover_letter_upload(field) and field.key not in answers:
                answers[field.key] = ProposedAnswer(
                    COVER_LETTER_FILENAME, ApplyAnswerSource.AI, LLM_ANSWER_CONFIDENCE
                )
        return letter

    @staticmethod
    def _parse_letter(text: str) -> str | None:
        """Extract ``{"letter": "..."}``; fall back to raw prose."""
        try:
            data: object = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            raw = data.get("letter")
            if isinstance(raw, str):
                letter = raw.strip()
            else:
                return None
        else:
            letter = text.strip()
        if not letter:
            return None
        return letter[:LLM_COVER_LETTER_MAX_CHARS][:COVER_LETTER_BODY_MAX_LENGTH]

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
        target: str = "answers",
    ) -> None:
        payload: dict[str, object] = {
            "run_id": int(run.id),
            "model": self._model,
            "target": target,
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
