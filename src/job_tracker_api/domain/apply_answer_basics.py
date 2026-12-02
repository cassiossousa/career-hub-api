"""Canonical-slot answers derivable from resume/portfolio basics.

Split from ``apply_answer_slots`` for the module-length gate; consumed by
``apply_answers``. See ``.agents/context/0029-apply-runs.md``.
"""

from __future__ import annotations

from job_tracker_api.domain.apply_forms import ApplyAnswerSource, ProposedAnswer
from job_tracker_api.domain.portfolio_content import PortfolioBasics

_BUILTIN_CONFIDENCE = 0.9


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


def builtin_answer(slot: str, *, basics: PortfolioBasics) -> ProposedAnswer | None:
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
    if slot == "pronouns" and basics.pronouns:
        return ProposedAnswer(basics.pronouns, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    if slot == "email":
        email = _link_url(basics, "email")
        if email:
            return ProposedAnswer(email, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    if slot in {"linkedin", "github", "website"}:
        url = _link_url(basics, slot)
        if url:
            return ProposedAnswer(url, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    return None
