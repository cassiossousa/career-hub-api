"""Deterministic text normalization for match scoring.

NFKC normalize, strip combining marks (accent folding), casefold, split on
non-word characters, drop tokens shorter than 2 chars, map a small curated
alias table (Workday-skills-cloud-style related terms), then strip a single
trailing plural "s". No external corpus, no clock, no randomness.

Internal helpers are underscore-prefixed; consumers import ``_tokens`` /
``_content_tokens`` from sibling matching modules only.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

__all__ = ["_content_tokens", "_tokens"]


# --- Tokenization -----------------------------------------------------------
#
# Deterministic approximation of ATS stemming (Lever-style word forms):
# NFKC normalize, strip combining marks (accent folding), casefold, split on
# non-word characters, drop tokens shorter than 2 chars, map a small curated
# alias table (Workday-skills-cloud-style related terms), then strip a single
# trailing plural "s". No external corpus, no clock, no randomness.

_MIN_TOKEN_LENGTH = 2
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)

SKILL_ALIASES: Mapping[str, str] = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "k8s": "kubernetes",
    "golang": "go",
    "nodejs": "node",
    "reactjs": "react",
    "vuejs": "vue",
    "angularjs": "angular",
}

# English + Portuguese function words that carry no matching signal.
_STOPWORDS = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "por",
        "para",
        "pra",
        "com",
        "sem",
        "sob",
        "sobre",
        "entre",
        "ate",
        "apos",
        "ante",
        "contra",
        "perante",
        "e",
        "ou",
        "mas",
        "que",
        "se",
        "como",
        "mais",
        "muito",
        "pouco",
        "ja",
        "ainda",
        "ser",
        "estar",
        "foi",
        "era",
        "sao",
        "ter",
        "ha",
        "ao",
        "aos",
        "the",
        "an",
        "and",
        "or",
        "but",
        "if",
        "then",
        "else",
        "when",
        "at",
        "by",
        "for",
        "with",
        "about",
        "into",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "to",
        "from",
        "up",
        "down",
        "in",
        "out",
        "on",
        "off",
        "over",
        "under",
        "again",
        "further",
        "once",
        "here",
        "there",
        "all",
        "any",
        "both",
        "each",
        "few",
        "other",
        "some",
        "such",
        "nor",
        "not",
        "only",
        "own",
        "same",
        "so",
        "than",
        "too",
        "very",
        "can",
        "will",
        "just",
        "should",
        "now",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "having",
        "does",
        "did",
        "doing",
        "would",
        "could",
        "ought",
        "i",
        "you",
        "he",
        "she",
        "it",
        "we",
        "they",
        "them",
        "his",
        "her",
        "its",
        "their",
        "our",
        "your",
        "my",
        "me",
        "him",
        "us",
        "this",
        "that",
        "these",
        "those",
        "am",
        "of",
        "seu",
        "sua",
        "seus",
        "suas",
        "nosso",
        "nossa",
        "meu",
        "minha",
        "teu",
        "tua",
        "dele",
        "dela",
        "este",
        "esta",
        "esse",
        "essa",
        "aquele",
        "aquela",
        "isto",
        "isso",
        "aquilo",
        "será",
        "serao",
        "é",
    }
)


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _stem(token: str) -> str:
    # Plural "s" only after a consonant: "skills"->"skill" but
    # "kubernetes"/"typescript" stay intact.
    if (
        len(token) > 3
        and token.endswith("s")
        and token[-2] not in "aeiou"
        and not token.endswith(("ss", "us", "is"))
    ):
        return token[:-1]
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
