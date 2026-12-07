"""Deterministic answer resolution for apply runs.

Maps extracted ATS form fields to proposed answers using, in order:
profile facts (canonical keys), resume basics (name/location/links), and
generated file attachments (resume.txt / cover_letter.txt). Fields the
deterministic pass cannot answer are surfaced to the LLM drafter — but
only free-text ones; canonical questions (work auth, salary, …) must
come from facts or stay blank for a human. Field-text normalization and
canonical-slot resolution live in ``apply_answer_slots``. See
``.agents/context/0029-apply-runs.md`` and ``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import re
from collections.abc import Container, Sequence
from dataclasses import dataclass

from job_tracker_api.domain.apply_answer_basics import builtin_answer
from job_tracker_api.domain.apply_answer_slots import (
    CANONICAL_SLOTS,
    _fact_for_text,
    _field_text,
    _field_text_and_starts,
    _find_fact,
    _match_slot,
    _norm,
)
from job_tracker_api.domain.apply_artifacts import (
    COVER_LETTER_FILENAME,
    RESUME_FILENAME,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact


def slot_values(
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics | None,
    salary_expectation: str | None = None,
) -> dict[str, str]:
    """Resolve every canonical slot to its best value, independent of form fields.

    Powers the fill-plan payload: consumers that meet fields at runtime
    (the browser extension walking an ATS wizard, or a human copy-pasting)
    match DOM labels against these slot names. Facts win over resume
    basics, mirroring ``_answer_for_field`` precedence; slots with no
    resolvable value are simply absent.
    """
    values: dict[str, str] = {}
    for slot in CANONICAL_SLOTS:
        value = _slot_value(slot, facts=facts, basics=basics)
        if value is not None:
            values[slot] = value
    # Service-resolved salary (job range or market benchmark) fills the slot
    # only when no fact/builtin claimed it — facts always win.
    if salary_expectation and "salary_expectation" not in values:
        values["salary_expectation"] = salary_expectation
    return values


def _slot_value(
    slot: str,
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics | None,
) -> str | None:
    """Best value for one canonical slot: fact first, then resume basics."""
    fact = _find_fact(facts, slot)
    if fact is not None:
        return fact.value
    if basics is None:
        return None
    builtin = builtin_answer(slot, basics=basics)
    if builtin is not None and builtin.value:
        return builtin.value
    return None


_CV_RE = re.compile(r"\bcv\b")

_FACT_SUBSTRING_CONFIDENCE = 0.8
_SLOT_FACT_CONFIDENCE = 0.9

# LLM drafting bounds: only free-text controls, capped per run so a
# pathological form cannot produce an unbounded prompt.
_LLM_FIELD_KINDS = frozenset({ApplyFormFieldKind.TEXT, ApplyFormFieldKind.TEXTAREA})
LLM_MAX_FIELDS_PER_RUN = 20


TEMPLATE_ANSWER_CONFIDENCE = 0.6


def propose_cover_letter_uploads(
    fields: Sequence[ApplyFormField],
    answers: dict[str, ProposedAnswer],
    *,
    source: ApplyAnswerSource,
    confidence: float,
) -> None:
    """Point unanswered cover-letter upload fields at a generated letter."""
    for field in fields:
        if is_cover_letter_upload(field) and field.key not in answers:
            answers[field.key] = ProposedAnswer(COVER_LETTER_FILENAME, source, confidence)


def is_cover_letter_upload(field: ApplyFormField) -> bool:
    """True when a file-upload field asks for a cover letter attachment."""
    if field.kind is not ApplyFormFieldKind.FILE:
        return False
    text = _field_text(field)
    return "coverletter" in text or "coverletter" in _norm(field.section or "")


@dataclass(frozen=True, slots=True)
class AnswerContext:
    """Resolution inputs shared by ``resolve_answers`` and its helpers."""

    facts: Sequence[ProfileFact]
    basics: PortfolioBasics
    has_resume: bool
    has_cover_letter: bool
    salary_expectation: ProposedAnswer | None = None


def _cover_letter_file_answer(has_cover_letter: bool) -> ProposedAnswer | None:
    if not has_cover_letter:
        return None
    return ProposedAnswer(COVER_LETTER_FILENAME, ApplyAnswerSource.COVER_LETTER, 1.0)


def _is_resume_upload(field: ApplyFormField, text: str) -> bool:
    lowered = f"{field.key} {field.label}".lower()
    return "resume" in text or "curriculumvitae" in text or _CV_RE.search(lowered) is not None


def _file_answer(field: ApplyFormField, context: AnswerContext) -> ProposedAnswer | None:
    """Map file-upload fields to generated attachments."""
    if is_cover_letter_upload(field):
        return _cover_letter_file_answer(context.has_cover_letter)
    if _is_resume_upload(field, _field_text(field)) and context.has_resume:
        return ProposedAnswer(RESUME_FILENAME, ApplyAnswerSource.RESUME, 1.0)
    return None


def resolve_answers(
    fields: Sequence[ApplyFormField],
    *,
    context: AnswerContext,
) -> dict[str, ProposedAnswer]:
    """Propose an answer per field; unmatched fields are simply absent."""
    answers: dict[str, ProposedAnswer] = {}
    for field in fields:
        answer = _answer_for_field(field, context)
        if answer is not None:
            answers[field.key] = answer
    return answers


def _answer_for_field(
    field: ApplyFormField,
    context: AnswerContext,
) -> ProposedAnswer | None:
    if field.kind is ApplyFormFieldKind.FILE:
        return _file_answer(field, context)
    text, starts = _field_text_and_starts(field)
    fact = _fact_for_text(text, context.facts)
    if fact is not None:
        return ProposedAnswer(fact.value, ApplyAnswerSource.FACT, _FACT_SUBSTRING_CONFIDENCE)
    slot = _match_slot(text, starts)
    if slot is None:
        return None
    return _slot_answer(slot, context)


def _slot_answer(slot: str, context: AnswerContext) -> ProposedAnswer | None:
    """Fact > resume builtin > service-resolved salary for one slot."""
    fact = _find_fact(context.facts, slot)
    if fact is not None:
        return ProposedAnswer(fact.value, ApplyAnswerSource.FACT, _SLOT_FACT_CONFIDENCE)
    builtin = builtin_answer(slot, basics=context.basics)
    if builtin is not None:
        return builtin
    if slot == "salary_expectation":
        return context.salary_expectation
    return None


def llm_candidate_fields(
    fields: Sequence[ApplyFormField], answered_keys: Container[str]
) -> tuple[ApplyFormField, ...]:
    """Unanswered free-text fields eligible for LLM drafting.

    Fields matching a canonical slot (work authorization, salary,
    demographics, …) are excluded even when unanswered: a guessed answer
    to a legal or certification question is never acceptable, so those
    stay blank for the human reviewer. Selects, files, booleans, dates,
    and unknown controls are likewise out of scope for v1.
    """
    candidates: list[ApplyFormField] = []
    for field in fields:
        if field.key in answered_keys or field.kind not in _LLM_FIELD_KINDS:
            continue
        text, starts = _field_text_and_starts(field)
        if _match_slot(text, starts) is not None:
            continue
        candidates.append(field)
        if len(candidates) >= LLM_MAX_FIELDS_PER_RUN:
            break
    return tuple(candidates)
