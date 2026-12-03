"""Parsing for LLM draft completions: strict JSON in, bounded answers out.

LLM output is untrusted — every parser ignores unknown keys, non-string
values, and oversized text rather than failing the run. See
``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import json

from job_tracker_api.domain.apply_forms import (
    ANSWER_VALUE_MAX_LENGTH,
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.cover_letters import COVER_LETTER_BODY_MAX_LENGTH

LLM_ANSWER_CONFIDENCE = 0.6
LLM_COVER_LETTER_MAX_CHARS = 10_000


def _draft_answer(
    key: object, value: object, wanted: set[str]
) -> tuple[str, ProposedAnswer] | None:
    if not isinstance(key, str) or key not in wanted or not isinstance(value, str):
        return None
    cleaned = value.strip()[:ANSWER_VALUE_MAX_LENGTH]
    if not cleaned:
        return None
    return key, ProposedAnswer(cleaned, ApplyAnswerSource.AI, LLM_ANSWER_CONFIDENCE)


def parse_answer_drafts(
    text: str, candidates: tuple[ApplyFormField, ...]
) -> dict[str, ProposedAnswer]:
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
        entry = _draft_answer(key, value, wanted)
        if entry is not None:
            parsed[entry[0]] = entry[1]
    return parsed


def parse_cover_letter(text: str) -> str | None:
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
