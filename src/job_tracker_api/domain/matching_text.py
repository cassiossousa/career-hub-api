"""Deterministic text normalization for match scoring.

NFKC normalize, strip combining marks (accent folding), casefold, split on
non-word characters, drop tokens shorter than 2 chars, map a small curated
alias table (Workday-skills-cloud-style related terms), then strip a single
trailing plural "s". No external corpus, no clock, no randomness.

The alias table, stopword list, and skill-phrase table live in
``matching_lexicon``, ``matching_stopwords``, and the phrase loader below.
Internal helpers are underscore-prefixed; consumers import ``_tokens`` /
``_content_tokens`` from sibling matching modules only.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from functools import cache
from importlib import resources
from pathlib import Path

from job_tracker_api.domain.matching_lexicon import SKILL_ALIASES
from job_tracker_api.domain.matching_stopwords import _STOPWORDS

__all__ = ["_content_token_seq", "_content_tokens", "_tokens"]


# --- Tokenization -----------------------------------------------------------

_MIN_TOKEN_LENGTH = 2
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _coes_stem(token: str) -> str | None:
    if len(token) > 5 and token.endswith("coes"):
        return token[:-4] + "cao"
    return None


def _ses_stem(token: str) -> str | None:
    if len(token) > 5 and token.endswith(("eses", "ises", "oses")):
        return token[:-2]
    return None


def _plural_s_stem(token: str) -> str | None:
    # Plural "s" only after a consonant: "skills"->"skill" but
    # "kubernetes"/"typescript" stay intact.
    if (
        len(token) > 3
        and token.endswith("s")
        and token[-2] not in "aeiou"
        and not token.endswith(("ss", "us", "is"))
    ):
        return token[:-1]
    return None


def _stem(token: str) -> str:
    # pt-BR plural classes run before the generic "s" rule:
    # -ções -> -ção ("aplicacoes"->"aplicacao"), -eses/-ises/-oses ->
    # singular ("portugueses"->"portugues", "paises"->"pais"). The suffix
    # guards keep English "-ses" plurals ("courses", "uses") intact.
    for stemmer in (_coes_stem, _ses_stem, _plural_s_stem):
        result = stemmer(token)
        if result is not None:
            return result
    return token


def _canonical(raw: str) -> str:
    aliased = SKILL_ALIASES.get(raw)
    if aliased is not None:
        return aliased
    return SKILL_ALIASES.get(_stem(raw), _stem(raw))


def _canonical_tokens(text: str) -> tuple[str, ...]:
    """Canonical per-token stream *without* phrase fusion.

    Used to derive ``SKILL_PHRASES`` variant keys, so phrase detection and
    real tokenization can never drift apart.
    """
    return tuple(
        _canonical(raw)
        for raw in _TOKEN_RE.findall(_normalize(text))
        if len(raw) >= _MIN_TOKEN_LENGTH
    )


def _fuse_phrases(tokens: tuple[str, ...]) -> tuple[str, ...]:
    """Greedy longest-match fusion of canonical skill phrases.

    A matched variant is replaced by its canonical id (constituents do
    not survive): partial unigram overlap must not half-satisfy a
    canonical skill, and cross-language variants must score identically.
    """
    fused: list[str] = []
    i = 0
    while i < len(tokens):
        for size in range(min(_PHRASE_MAX_LEN, len(tokens) - i), 0, -1):
            canonical = _PHRASE_LOOKUP.get(tokens[i : i + size])
            if canonical is not None:
                fused.append(canonical)
                i += size
                break
        else:
            fused.append(tokens[i])
            i += 1
    return tuple(fused)


def _tokens(text: str) -> tuple[str, ...]:
    return _fuse_phrases(_canonical_tokens(text))


def _content_tokens(text: str) -> frozenset[str]:
    """Normalized, alias-mapped, stopword-free token set."""
    return frozenset(token for token in _tokens(text) if token not in _STOPWORDS)


def _content_token_seq(text: str) -> tuple[str, ...]:
    """Ordered, stopword-free token stream (for n-gram extraction)."""
    return tuple(token for token in _tokens(text) if token not in _STOPWORDS)


# --- Skill-phrase table -----------------------------------------------------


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


# Phrase lookup: canonical-token variant sequence -> canonical id. Built
# once at import; variants canonicalize through the same pipeline as real
# text, so keys are always in post-alias/post-stem token space.
_PHRASE_LOOKUP: dict[tuple[str, ...], str] = {
    seq: canonical
    for canonical, variants in SKILL_PHRASES.items()
    for variant in variants
    if (seq := _canonical_tokens(variant))
}
_PHRASE_MAX_LEN = max((len(seq) for seq in _PHRASE_LOOKUP), default=0)
