"""Canonical skill-phrase table for match scoring.

Gupy-style semantic layer: multi-word skills and their pt-BR/EN surface
variants fuse into one canonical token inside ``matching_text._tokens``,
so "machine learning" and "aprendizado de máquina" are the same match
unit. Keys are *raw surface forms*; ``matching_text`` canonicalizes each
variant through the same alias/stem pipeline as real text, so table
entries can never drift from tokenization rules.

A fused phrase replaces its constituent tokens — partial unigram overlap
must not half-satisfy a canonical skill. Single-word canonicals only
need entries when a surface variant differs from the canonical token
itself (``sso`` -> ``single sign on``); identity singles belong in
``matching_lexicon.SKILL_ALIASES`` instead.

The table lives in ``matching_phrases.json`` (package data, same pattern
as ``apply_slot_rules.json``) so it reviews as data, not code. Stdlib
only; no clock, no randomness.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from importlib import resources
from pathlib import Path


def _require_str(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"matching phrases: {what} must be a non-empty string")
    return value


def _parse_entry(canonical: object, variants: object) -> tuple[str, tuple[str, ...]]:
    key = _require_str(canonical, "canonical keys")
    if not isinstance(variants, list) or not variants:
        raise ValueError(f"matching phrases: '{key}' needs a non-empty list")
    return key, tuple(_require_str(v, f"'{key}' variant") for v in variants)


def _parse_phrases(payload: object) -> dict[str, tuple[str, ...]]:
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ValueError("matching phrases: unsupported payload")
    raw = payload.get("phrases")
    if not isinstance(raw, dict) or not raw:
        raise ValueError("matching phrases: 'phrases' must be a non-empty object")
    return dict(_parse_entry(canonical, variants) for canonical, variants in raw.items())


def _read_text(path: Path | None) -> str:
    if path is not None:
        return path.read_text(encoding="utf-8")
    return (
        resources.files("job_tracker_api.domain")
        .joinpath("matching_phrases.json")
        .read_text(encoding="utf-8")
    )


@cache
def load_skill_phrases(path: Path | None = None) -> Mapping[str, tuple[str, ...]]:
    """Load the canonical phrase table (cached; ``path`` overrides for tests)."""
    return _parse_phrases(json.loads(_read_text(path)))


SKILL_PHRASES: Mapping[str, tuple[str, ...]] = load_skill_phrases()
