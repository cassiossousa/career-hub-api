"""Deterministic text normalization for match scoring.

NFKC normalize, strip combining marks (accent folding), casefold, split on
non-word characters, drop tokens shorter than 2 chars, map a small curated
alias table (Workday-skills-cloud-style related terms), then strip a single
trailing plural "s". No external corpus, no clock, no randomness.

The alias table and stopword list live in ``matching_lexicon``. Internal
helpers are underscore-prefixed; consumers import ``_tokens`` /
``_content_tokens`` from sibling matching modules only.
"""

from __future__ import annotations

import re
import unicodedata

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


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(
        _canonical(raw)
        for raw in _TOKEN_RE.findall(_normalize(text))
        if len(raw) >= _MIN_TOKEN_LENGTH
    )


def _content_tokens(text: str) -> frozenset[str]:
    """Normalized, alias-mapped, stopword-free token set."""
    return frozenset(token for token in _tokens(text) if token not in _STOPWORDS)


def _content_token_seq(text: str) -> tuple[str, ...]:
    """Ordered, stopword-free token stream (for n-gram extraction)."""
    return tuple(token for token in _tokens(text) if token not in _STOPWORDS)
