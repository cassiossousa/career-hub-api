"""Field-text normalization and canonical-slot resolution for apply answers.

Maps extracted ATS form fields to canonical slots (``first_name``,
``work_authorization``, …) and resolves each slot against profile facts or
resume basics. Consumed by ``apply_answers``; see
``.agents/context/0029-apply-runs.md``.

The pattern -> slot table and per-slot substring exclusions live in
``apply_slot_rules.json`` (loaded via ``apply_slot_rules``) — the shared
contract mirrored by the browser extension. First substring match wins, so
entry order is load-bearing: pronome before nome, secondary email before
email, orientation before sex, etc.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from job_tracker_api.domain.apply_forms import ApplyFormField
from job_tracker_api.domain.apply_slot_rules import load_slot_rules
from job_tracker_api.domain.profile_facts import ProfileFact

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
_RULES = load_slot_rules()
CANONICAL_SLOTS: tuple[str, ...] = tuple(dict.fromkeys(entry.slot for entry in _RULES.patterns))


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower())
    return _NORMALIZE_RE.sub("", _MARKS_RE.sub("", decomposed))


def _field_text(field: ApplyFormField) -> str:
    parts = [field.key, field.label]
    if field.section:
        parts.append(field.section)
    return _norm(" ".join(parts))


def _match_slot(text: str) -> str | None:
    rules = load_slot_rules()
    for entry in rules.patterns:
        if entry.pattern in text:
            # Per-slot substring exclusions (e.g. "nome da empresa" must not
            # claim full_name, "cargo" must not claim rg) are declared in
            # apply_slot_rules.json under "slotExclusions".
            exclusions = rules.slot_exclusions.get(entry.slot, ())
            if any(term in text for term in exclusions):
                continue
            return entry.slot
    return None


def _key_matches_slot(key: str, slot_norm: str) -> bool:
    return (
        key == slot_norm or key.startswith(slot_norm) or key.endswith(slot_norm) or slot_norm in key
    )


def _find_fact(facts: Sequence[ProfileFact], slot: str) -> ProfileFact | None:
    """Match a canonical slot to a fact key (exact or affix match)."""
    slot_norm = _norm(slot)
    best: ProfileFact | None = None
    best_len = 0
    for fact in facts:
        key = _norm(fact.key)
        if len(key) < 4 or not _key_matches_slot(key, slot_norm):
            continue
        if len(key) > best_len:
            best, best_len = fact, len(key)
    return best


def _fact_for_text(text: str, facts: Sequence[ProfileFact]) -> ProfileFact | None:
    """Substring pass: a fact key appearing verbatim in the field text."""
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) >= 4 and key in text and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best
