"""Field-text normalization and canonical-slot resolution for apply answers.

Maps extracted ATS form fields to canonical slots (``first_name``,
``work_authorization``, …) and resolves each slot against profile facts or
resume basics. Consumed by ``apply_answers``; see
``.agents/context/0029-apply-runs.md``.

The pattern -> slot table and per-slot substring exclusions live in
``apply_slot_rules.json`` (loaded via ``apply_slot_rules``) — the shared
contract mirrored by the browser extension. First match wins, so entry
order is load-bearing: pronome before nome, secondary email before
email, orientation before sex, etc. A pattern only matches when it spans
whole normalized words — substring hits inside a longer word (``city``
inside ``ethnicity``, ``phone`` inside ``microphone``) are rejected, which
keeps incidental collisions from claiming the wrong slot: a pattern must
begin on a word boundary, so ``city`` cannot match inside ``ethnicity``
or ``capacity`` while ``sex`` still resolves ``sexo``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Container, Sequence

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
