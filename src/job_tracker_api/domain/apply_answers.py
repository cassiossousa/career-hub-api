"""Deterministic answer resolution for apply runs.

Maps extracted ATS form fields to proposed answers using, in order:
profile facts (canonical keys), resume basics (name/location/links), and
generated file attachments (resume.txt / cover_letter.txt). Fields the
deterministic pass cannot answer are surfaced to the LLM drafter — but
only free-text ones; canonical questions (work auth, salary, …) must
come from facts or stay blank for a human. Fact matching lives in
``apply_facts``, resume-basics answers in ``apply_answer_basics``, and
the flat fill-plan map in ``apply_slot_values``. See
``.agents/context/0029-apply-runs.md`` and ``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Container, Sequence
from dataclasses import dataclass

from job_tracker_api.domain.apply_answer_basics import builtin_answer
from job_tracker_api.domain.apply_facts import _find_fact
from job_tracker_api.domain.apply_forms import (
    COVER_LETTER_FILENAME,
    RESUME_FILENAME,
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_slot_rules import load_slot_rules
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact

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
    slot = _match_slot(text, starts)
    # Salary is service-resolved (job range > benchmark > fact): a substring
    # fact claim must not pre-empt that precedence for the canonical slot.
    if slot == "salary_expectation":
        return _slot_answer(slot, context)
    fact = _fact_for_text(text, context.facts)
    if fact is not None:
        return ProposedAnswer(fact.value, ApplyAnswerSource.FACT, _FACT_SUBSTRING_CONFIDENCE)
    if slot is None:
        return None
    return _slot_answer(slot, context)


def _slot_answer(slot: str, context: AnswerContext) -> ProposedAnswer | None:
    """Service-resolved salary > fact > resume builtin.

    ``salary_expectation`` is special: the service resolution already
    applies role-first precedence (job range > benchmark > fact), so it
    must not be pre-empted by a raw fact claim.
    """
    if slot == "salary_expectation" and context.salary_expectation is not None:
        return context.salary_expectation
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


# --- slot matching -----------------------------------------------


_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")
# Combining diacritical marks (U+0300-U+036F): NFD splits "ç" into "c" + mark,
# so stripping marks transliterates instead of dropping the letter — this is
# what makes pt-BR labels like "localização" match "localizacao" patterns.
_MARKS_RE = re.compile(r"[\u0300-\u036f]")

# Every canonical slot the resolver can produce, in first-match order.
# The fill-plan endpoint exposes these as a flat ``slot -> value`` map so
# consumers that discover form fields at runtime (browser extension,
# copy-paste sheet) can match labels without the backend's field list.
# Derived from the loaded rules so the JSON contract stays the single source.
CANONICAL_SLOTS: tuple[str, ...] = tuple(
    dict.fromkeys(entry.slot for entry in load_slot_rules().patterns)
)


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower())
    return _NORMALIZE_RE.sub("", _MARKS_RE.sub("", decomposed))


def _norm_with_word_starts(value: str) -> tuple[str, frozenset[int]]:
    """Normalized blob plus the offset where each word starts.

    ``_norm`` concatenates every ``[a-z0-9]+`` run, so word boundaries are
    lost; this variant records token-start offsets so pattern matching can
    require a match to begin on a word boundary instead of anywhere inside
    a longer word.
    """
    decomposed = unicodedata.normalize("NFD", value.lower())
    stripped = _MARKS_RE.sub("", decomposed)
    tokens = [token for token in _NORMALIZE_RE.split(stripped) if token]
    starts: set[int] = set()
    position = 0
    for token in tokens:
        starts.add(position)
        position += len(token)
    return "".join(tokens), frozenset(starts)


def _field_parts(field: ApplyFormField) -> list[str]:
    parts = [field.key, field.label]
    if field.section:
        parts.append(field.section)
    return parts


def _field_text(field: ApplyFormField) -> str:
    return _norm(" ".join(_field_parts(field)))


def _field_text_and_starts(field: ApplyFormField) -> tuple[str, frozenset[int]]:
    return _norm_with_word_starts(" ".join(_field_parts(field)))


def _pattern_hit(pattern: str, blob: str, starts: Container[int]) -> bool:
    """True when ``pattern`` occurs in ``blob`` starting on a word boundary.

    The match may end mid-word so plural/prefixed forms still resolve
    (``sex`` -> ``sexo``, ``email`` -> ``emails``); what it may not do is
    begin inside a word, which is what let ``city`` claim ``ethnicity``.
    """
    start = blob.find(pattern)
    while start != -1:
        if start in starts:
            return True
        start = blob.find(pattern, start + 1)
    return False


def _match_slot(blob: str, starts: Container[int]) -> str | None:
    rules = load_slot_rules()
    for entry in rules.patterns:
        if not _pattern_hit(entry.pattern, blob, starts):
            continue
        # Per-slot substring exclusions (e.g. "nome da empresa" must not
        # claim full_name, "cargo" must not claim rg) are declared in
        # apply_slot_rules.json under "slotExclusions".
        exclusions = rules.slot_exclusions.get(entry.slot, ())
        if any(term in blob for term in exclusions):
            continue
        return entry.slot
    return None


def _fact_for_text(text: str, facts: Sequence[ProfileFact]) -> ProfileFact | None:
    """Substring pass: a fact key appearing verbatim in the field text."""
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) >= 4 and key in text and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best
