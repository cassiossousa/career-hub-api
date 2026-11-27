"""LLM cover-letter drafting for apply runs.

A second batched completion drafts a cover letter when the inspected
form wants one and none is persisted; the letter stays run-scoped in
the artifact preview until a human approves — it is never written to
the cover-letter store on its own. Shares the answer drafter's budget
accounting and audit events. See
``docs/adr/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.apply_answers import is_cover_letter_upload
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    resume_to_text,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.profile_facts import ProfileFact
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.apply_llm_parse import (
    LLM_ANSWER_CONFIDENCE,
    parse_cover_letter,
)
from job_tracker_api.services.apply_llm_prompts import build_cover_letter_prompt

LLM_COVER_LETTER_MAX_TOKENS = 1200


class ApplyCoverLetterDrafter(ApplyAnswerDrafter):
    """``ApplyAnswerDrafter`` plus run-scoped cover-letter drafting."""

    def draft_cover_letter(
        self,
        *,
        run: ApplyRun,
        job: Job,
        facts: Sequence[ProfileFact],
        resume_excerpt: str,
    ) -> str | None:
        """Draft a cover letter; ``None`` on budget exhaustion or failure."""
        system, user = build_cover_letter_prompt(
            job_title=job.title,
            company=job.company,
            facts=facts,
            resume_excerpt=resume_excerpt,
        )
        result = self._completion(
            run,
            prompt=(system, user),
            max_tokens=LLM_COVER_LETTER_MAX_TOKENS,
            target="cover_letter",
        )
        if result is None:
            return None
        completion, prompt_sha256 = result
        letter = parse_cover_letter(completion.text)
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
