"""Flat canonical-slot -> value map for apply fill plans.

Consumed by ``services.apply_fill``; fact > resume-basics precedence
mirrors ``apply_answers._slot_answer``. See
``.agents/context/0029-apply-runs.md``.
"""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.apply_answer_basics import builtin_answer
from job_tracker_api.domain.apply_facts import _find_fact
from job_tracker_api.domain.apply_slot_rules import load_slot_rules
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.profile_facts import ProfileFact

# Same derivation as ``apply_answers.CANONICAL_SLOTS`` — kept local so this
# module does not import the resolver for a one-line tuple.
_SLOTS: tuple[str, ...] = tuple(dict.fromkeys(entry.slot for entry in load_slot_rules().patterns))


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
    for slot in _SLOTS:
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
