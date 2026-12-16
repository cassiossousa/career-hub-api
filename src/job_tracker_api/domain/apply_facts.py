"""Canonical-slot -> profile-fact matching for apply answers.

``_norm`` transliterates so pt-BR labels match ASCII patterns; the
word-boundary rule lives in ``apply_answers`` where field text is
normalized with token offsets. Consumed by ``apply_answers`` and
``apply_slot_values``; see ``.agents/context/0029-apply-runs.md``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from job_tracker_api.domain.profile_facts import ProfileFact

_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")
# Combining diacritical marks (U+0300-U+036F): NFD splits "ç" into "c" + mark,
# so stripping marks transliterates instead of dropping the letter.
_MARKS_RE = re.compile(r"[\u0300-\u036f]")


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower())
    return _NORMALIZE_RE.sub("", _MARKS_RE.sub("", decomposed))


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
