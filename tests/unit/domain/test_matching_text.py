"""Property tests for match-scoring tokenization (matching_text).

``_tokens``/``_content_tokens`` are the deterministic normalization core of
runtime match scoring; these assert the invariants example tests can't:
subset relation, minimum token length, ASCII case-insensitivity, and
stopword exclusion (ADR 0025 / ADR 0028).
"""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from job_tracker_api.domain.matching_stopwords import _STOPWORDS
from job_tracker_api.domain.matching_text import (
    _content_tokens,
    _tokens,
)

MAX_EXAMPLES = 50

# Letters (any script), digits, whitespace, and common punctuation — enough
# entropy to exercise folding, stemming, aliases, and stopword filtering.
_TEXT = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z", "S")), max_size=200
)
# ASCII-only alphabet: upper() is a safe casefold inverse here.
_ASCII_TEXT = st.text(
    alphabet=st.sampled_from(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,-_/()"
    ),
    max_size=200,
)


@settings(max_examples=MAX_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_TEXT)
def test_tokens_is_deterministic(text: str) -> None:
    assert _tokens(text) == _tokens(text)
    assert _content_tokens(text) == _content_tokens(text)


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(_TEXT)
def test_content_tokens_are_a_subset_of_tokens(text: str) -> None:
    assert _content_tokens(text) <= frozenset(_tokens(text))


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(_TEXT)
def test_tokens_have_minimum_length(text: str) -> None:
    # _MIN_TOKEN_LENGTH=2 is enforced pre-canonicalization; aliases and the
    # single-trailing-s stem can never shrink a token below 2 chars.
    assert all(len(token) >= 2 for token in _tokens(text))


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(_TEXT)
def test_content_tokens_exclude_stopwords(text: str) -> None:
    assert _content_tokens(text).isdisjoint(_STOPWORDS)


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(_ASCII_TEXT)
def test_ascii_case_does_not_change_tokens(text: str) -> None:
    # _normalize casefolds; for ASCII input upper() must not change output.
    assert _tokens(text.upper()) == _tokens(text)
    assert _content_tokens(text.upper()) == _content_tokens(text)


def test_skill_phrase_fuses_to_canonical_token() -> None:
    # matching_phrases.SKILL_PHRASES: "machine learning" and its pt-BR
    # variant collapse to one canonical token inside _tokens.
    assert _tokens("Machine Learning") == ("machine learning",)
    assert _tokens("aprendizado de máquina") == ("machine learning",)
    assert _content_tokens("banco de dados") == frozenset({"database"})


def test_alias_lookup_beats_stemmed_fallback() -> None:
    # "nodejs" is an alias key that also plural-stems; the direct alias hit
    # must win over the stemmed lookup path.
    assert _tokens("nodejs") == ("node",)


def test_coes_stem_length_boundary() -> None:
    assert _tokens("acoes") == ("acoes",)
    assert _tokens("xxcoes") == ("xxcao",)


def test_ses_stem_length_and_suffixes() -> None:
    assert _tokens("xises") == ("xises",)
    assert _tokens("xxises") == ("xxis",)
    assert _tokens("reposes") == ("repos",)


def test_plural_s_requires_consonant_and_length() -> None:
    assert _tokens("texas") == ("texas",)
    assert _tokens("jets") == ("jet",)
