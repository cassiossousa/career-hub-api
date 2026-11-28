"""Deterministic answer resolution for apply runs.

Maps extracted ATS form fields to proposed answers using, in order:
profile facts (canonical keys), resume basics (name/location/links), and
generated file attachments (resume.txt / cover_letter.txt). Fields the
deterministic pass cannot answer are surfaced to the LLM drafter — but
only free-text ones; canonical questions (work auth, salary, …) must
come from facts or stay blank for a human. See
``.agents/context/0029-apply-runs.md`` and ``.agents/context/0031-llm-answer-drafts.md``.
"""

from __future__ import annotations

import re
from collections.abc import Container, Sequence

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

_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")
_CV_RE = re.compile(r"\bcv\b")

# Ordered (normalized pattern -> canonical slot). First substring match wins;
# the broad "name" pattern is last and guarded against company/user contexts.
_FIELD_SLOTS: tuple[tuple[str, str], ...] = (
    ("firstname", "first_name"),
    ("givenname", "first_name"),
    ("lastname", "last_name"),
    ("familyname", "last_name"),
    ("surname", "last_name"),
    ("fullname", "full_name"),
    ("email", "email"),
    ("phone", "phone"),
    ("mobile", "phone"),
    ("telephone", "phone"),
    ("location", "location"),
    ("city", "location"),
    ("linkedin", "linkedin"),
    ("github", "github"),
    ("website", "website"),
    ("portfolio", "website"),
    ("workauthorization", "work_authorization"),
    ("authorizedtowork", "work_authorization"),
    ("eligibletowork", "work_authorization"),
    ("sponsorship", "sponsorship"),
    ("visa", "sponsorship"),
    ("salaryexpectation", "salary_expectation"),
    ("salary", "salary_expectation"),
    ("compensation", "salary_expectation"),
    ("relocation", "relocation"),
    ("willingtorelocate", "relocation"),
    ("startdate", "start_date"),
    ("availability", "start_date"),
    ("pronouns", "pronouns"),
    ("gender", "gender"),
    ("ethnicity", "ethnicity"),
    ("race", "ethnicity"),
    ("veteran", "veteran_status"),
    ("disability", "disability_status"),
    ("name", "full_name"),
)

_FACT_SUBSTRING_CONFIDENCE = 0.8
_SLOT_FACT_CONFIDENCE = 0.9
_BUILTIN_CONFIDENCE = 0.9

# LLM drafting bounds: only free-text controls, capped per run so a
# pathological form cannot produce an unbounded prompt.
_LLM_FIELD_KINDS = frozenset({ApplyFormFieldKind.TEXT, ApplyFormFieldKind.TEXTAREA})
LLM_MAX_FIELDS_PER_RUN = 20


def _norm(value: str) -> str:
    return _NORMALIZE_RE.sub("", value.lower())


def _field_text(field: ApplyFormField) -> str:
    parts = [field.key, field.label]
    if field.section:
        parts.append(field.section)
    return _norm(" ".join(parts))


def _match_slot(text: str) -> str | None:
    for pattern, slot in _FIELD_SLOTS:
        if pattern in text:
            if slot == "full_name" and ("company" in text or "user" in text or "file" in text):
                continue
            return slot
    return None


def _find_fact(facts: Sequence[ProfileFact], slot: str) -> ProfileFact | None:
    """Match a canonical slot to a fact key (exact or affix match)."""
    slot_norm = _norm(slot)
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) < 4:
            continue
        matches = (
            key == slot_norm
            or key.startswith(slot_norm)
            or key.endswith(slot_norm)
            or slot_norm in key
        )
        if matches and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best


def _fact_for_text(text: str, facts: Sequence[ProfileFact]) -> ProfileFact | None:
    """Substring pass: a fact key appearing verbatim in the field text."""
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) >= 4 and key in text and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best


def _link_url(basics: PortfolioBasics, kind: str) -> str | None:
    for link in basics.links:
        if link.kind.value == kind:
            url = link.url
            return url.removeprefix("mailto:") if kind == "email" else url
    return None


def _split_name(full_name: str) -> tuple[str | None, str | None]:
    parts = full_name.split()
    if not parts:
        return None, None
    if len(parts) == 1:
        return parts[0], None
    return parts[0], " ".join(parts[1:])


def _builtin_answer(slot: str, *, basics: PortfolioBasics) -> ProposedAnswer | None:
    """Answers derivable from resume basics without a profile fact."""
    if slot == "first_name":
        first, _last = _split_name(basics.full_name)
        return (
            ProposedAnswer(first or "", ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
            if first
            else None
        )
    if slot == "last_name":
        _first, last = _split_name(basics.full_name)
        return (
            ProposedAnswer(last or "", ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
            if last
            else None
        )
    if slot == "full_name":
        return ProposedAnswer(basics.full_name, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    if slot == "location" and basics.location:
        return ProposedAnswer(basics.location, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    if slot == "email":
        email = _link_url(basics, "email")
        if email:
            return ProposedAnswer(email, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    if slot in {"linkedin", "github", "website"}:
        url = _link_url(basics, slot)
        if url:
            return ProposedAnswer(url, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    return None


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


def _file_answer(
    field: ApplyFormField, *, has_resume: bool, has_cover_letter: bool
) -> ProposedAnswer | None:
    """Map file-upload fields to generated attachments."""
    if is_cover_letter_upload(field):
        if has_cover_letter:
            return ProposedAnswer(COVER_LETTER_FILENAME, ApplyAnswerSource.COVER_LETTER, 1.0)
        return None
    text = _field_text(field)
    lowered = f"{field.key} {field.label}".lower()
    is_resume = "resume" in text or "curriculumvitae" in text or _CV_RE.search(lowered)
    if is_resume and has_resume:
        return ProposedAnswer(RESUME_FILENAME, ApplyAnswerSource.RESUME, 1.0)
    return None


def resolve_answers(
    fields: Sequence[ApplyFormField],
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics,
    has_resume: bool,
    has_cover_letter: bool,
) -> dict[str, ProposedAnswer]:
    """Propose an answer per field; unmatched fields are simply absent."""
    answers: dict[str, ProposedAnswer] = {}
    for field in fields:
        answer = _answer_for_field(
            field,
            facts=facts,
            basics=basics,
            has_resume=has_resume,
            has_cover_letter=has_cover_letter,
        )
        if answer is not None:
            answers[field.key] = answer
    return answers


def _answer_for_field(
    field: ApplyFormField,
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics,
    has_resume: bool,
    has_cover_letter: bool,
) -> ProposedAnswer | None:
    if field.kind is ApplyFormFieldKind.FILE:
        return _file_answer(field, has_resume=has_resume, has_cover_letter=has_cover_letter)
    text = _field_text(field)
    fact = _fact_for_text(text, facts)
    if fact is not None:
        return ProposedAnswer(fact.value, ApplyAnswerSource.FACT, _FACT_SUBSTRING_CONFIDENCE)
    slot = _match_slot(text)
    if slot is not None:
        fact = _find_fact(facts, slot)
        if fact is not None:
            return ProposedAnswer(fact.value, ApplyAnswerSource.FACT, _SLOT_FACT_CONFIDENCE)
        return _builtin_answer(slot, basics=basics)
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
        if _match_slot(_field_text(field)) is not None:
            continue
        candidates.append(field)
        if len(candidates) >= LLM_MAX_FIELDS_PER_RUN:
            break
    return tuple(candidates)
