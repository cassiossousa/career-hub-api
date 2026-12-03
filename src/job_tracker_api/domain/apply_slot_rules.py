"""Declarative slot-matching rules for apply answers.

Loads ``apply_slot_rules.json`` — the shared contract mirrored by the
browser extension — into frozen rule objects. Stdlib only (domain purity);
the JSON file is package data loaded via ``importlib.resources``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path


@dataclass(frozen=True)
class SlotPattern:
    """One normalized-substring pattern mapped to a canonical slot."""

    pattern: str
    slot: str


@dataclass(frozen=True)
class SlotRuleSet:
    """Ordered patterns plus per-slot substring exclusions."""

    patterns: tuple[SlotPattern, ...]
    slot_exclusions: Mapping[str, tuple[str, ...]]


def _require_str(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"slot rules: {what} must be a non-empty string")
    return value


def _parse_patterns(raw: object) -> tuple[SlotPattern, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("slot rules: 'patterns' must be a non-empty list")
    patterns: list[SlotPattern] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("slot rules: each pattern must be an object")
        patterns.append(
            SlotPattern(
                pattern=_require_str(entry.get("pattern"), "'pattern'"),
                slot=_require_str(entry.get("slot"), "'slot'"),
            )
        )
    return tuple(patterns)


def _parse_exclusions(raw: object) -> dict[str, tuple[str, ...]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("slot rules: 'slotExclusions' must be an object")
    exclusions: dict[str, tuple[str, ...]] = {}
    for slot, terms in raw.items():
        if not isinstance(slot, str) or not isinstance(terms, list):
            raise ValueError("slot rules: exclusions must map strings to lists")
        exclusions[slot] = tuple(_require_str(term, "exclusion term") for term in terms)
    return exclusions


def _parse_rules(payload: object) -> SlotRuleSet:
    if not isinstance(payload, dict):
        raise ValueError("slot rules: top-level value must be an object")
    if payload.get("version") != 1:
        raise ValueError("slot rules: unsupported version")
    return SlotRuleSet(
        patterns=_parse_patterns(payload.get("patterns")),
        slot_exclusions=_parse_exclusions(payload.get("slotExclusions")),
    )


def _read_text(path: Path | None) -> str:
    if path is not None:
        return path.read_text(encoding="utf-8")
    return (
        resources.files("job_tracker_api.domain")
        .joinpath("apply_slot_rules.json")
        .read_text(encoding="utf-8")
    )


@cache
def load_slot_rules(path: Path | None = None) -> SlotRuleSet:
    """Load and validate the slot rules (cached; pass ``path`` to override)."""
    return _parse_rules(json.loads(_read_text(path)))
