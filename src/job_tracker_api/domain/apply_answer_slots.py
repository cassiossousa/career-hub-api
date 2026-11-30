"""Field-text normalization and canonical-slot resolution for apply answers.

Maps extracted ATS form fields to canonical slots (``first_name``,
``work_authorization``, …) and resolves each slot against profile facts or
resume basics. Consumed by ``apply_answers``; see
``.agents/context/0029-apply-runs.md``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact

_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")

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

_BUILTIN_CONFIDENCE = 0.9

# Every canonical slot the resolver can produce, in first-match order.
# The fill-plan endpoint exposes these as a flat ``slot -> value`` map so
# consumers that discover form fields at runtime (browser extension,
# copy-paste sheet) can match labels without the backend's field list.
CANONICAL_SLOTS: tuple[str, ...] = tuple(dict.fromkeys(slot for _pattern, slot in _FIELD_SLOTS))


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
