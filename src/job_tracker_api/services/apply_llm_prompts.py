"""Prompt builders for LLM drafting (apply answers + cover letters).

Pure functions: they return ``(system, user)`` prompt strings only.
Callers hash the user prompt for the audit event — the raw prompt is
never stored because it carries candidate context. ``FactSensitivity.PII``
facts are filtered here so they can never reach a third-party provider.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from job_tracker_api.domain.apply_forms import ApplyFormField
from job_tracker_api.domain.profile_facts import FactSensitivity, ProfileFact

LLM_PROMPT_FACT_LIMIT = 100
LLM_RESUME_EXCERPT_MAX_CHARS = 6_000

_ANSWERS_SYSTEM_PROMPT = (
    "You draft concise, truthful answers to job-application questions on "
    "behalf of the candidate. Use only the provided facts and context; "
    "never invent credentials, work authorization, salary expectations, "
    "or personal details. When the facts do not support an answer, return "
    "an empty string for that field. Respond with JSON only, in the form "
    '{"answers": {"<field key>": "<answer>"}}.'
)

_COVER_LETTER_SYSTEM_PROMPT = (
    "You draft a short, truthful cover letter for a job application on "
    "behalf of the candidate. Use only the provided facts, resume "
    "excerpt, and job context; never invent credentials, employers, or "
    "personal details. Three paragraphs, plain text, no placeholders. "
    'Respond with JSON only, in the form {"letter": "<letter>"}.'
)


def _non_pii_facts(facts: Sequence[ProfileFact]) -> list[dict[str, str]]:
    return [
        {"key": fact.key, "value": fact.value}
        for fact in facts
        if fact.sensitivity is not FactSensitivity.PII
    ][:LLM_PROMPT_FACT_LIMIT]


def build_llm_draft_prompt(
    *,
    job_title: str,
    company: str,
    fields: Sequence[ApplyFormField],
    facts: Sequence[ProfileFact],
) -> tuple[str, str]:
    """Build the (system, user) prompt for one batched answer-draft call."""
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
        "facts": _non_pii_facts(facts),
    }
    return _ANSWERS_SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False)


def build_cover_letter_prompt(
    *,
    job_title: str,
    company: str,
    facts: Sequence[ProfileFact],
    resume_excerpt: str,
) -> tuple[str, str]:
    """Build the (system, user) prompt for one cover-letter draft call."""
    payload = {
        "job": {"title": job_title, "company": company},
        "facts": _non_pii_facts(facts),
        "resume_excerpt": resume_excerpt[:LLM_RESUME_EXCERPT_MAX_CHARS],
    }
    return _COVER_LETTER_SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False)
