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


def _proposed(value: str | None) -> ProposedAnswer | None:
    if not value:
        return None
    return ProposedAnswer(value, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)


def _name_answer(slot: str, basics: PortfolioBasics) -> ProposedAnswer | None:
    if slot == "full_name":
        return ProposedAnswer(basics.full_name, ApplyAnswerSource.RESUME, _BUILTIN_CONFIDENCE)
    first, last = _split_name(basics.full_name)
    return _proposed({"first_name": first, "last_name": last}.get(slot))


def _attribute_answer(slot: str, basics: PortfolioBasics) -> ProposedAnswer | None:
    return _proposed({"location": basics.location, "pronouns": basics.pronouns}.get(slot))


def _link_answer(slot: str, basics: PortfolioBasics) -> ProposedAnswer | None:
    kinds = {"email", "linkedin", "github", "website"}
    if slot not in kinds:
        return None
    return _proposed(_link_url(basics, slot))


def builtin_answer(slot: str, *, basics: PortfolioBasics) -> ProposedAnswer | None:
    """Answers derivable from resume basics without a profile fact."""
    for resolver in (_name_answer, _attribute_answer, _link_answer):
        answer = resolver(slot, basics)
        if answer is not None:
            return answer
    return None
