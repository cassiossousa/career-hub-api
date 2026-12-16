"""Canonical skill-phrase fusion for match scoring (matching_phrases).

Multi-word skills must match as units across languages — Gupy-style
semantic equivalence: "machine learning" ≡ "aprendizado de máquina".
Fusion happens inside ``_tokens`` so every downstream consumer
(coverage, TF-IDF/BM25 docs, n-grams, reported terms) sees the same
canonical id. A fused phrase *replaces* its constituent tokens: partial
unigram overlap must not half-satisfy a canonical skill.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from job_tracker_api.domain.matching_phrases import SKILL_PHRASES
from job_tracker_api.domain.matching_stopwords import _STOPWORDS
from job_tracker_api.domain.matching_text import (
    _canonical_tokens,
    _content_tokens,
    _tokens,
)


def test_phrase_fusion_preserves_surrounding_tokens() -> None:
    assert _tokens("senior machine learning engineer") == (
        "senior",
        "machine learning",
        "engineer",
    )


def test_unrelated_text_is_untouched() -> None:
    assert _tokens("lorem ipsum dolor sit") == ("lorem", "ipsum", "dolor", "sit")


def test_partial_phrase_does_not_fuse() -> None:
    # "machine" alone is not the phrase; only the full variant fuses.
    assert _tokens("machine shop") == ("machine", "shop")


def test_overlapping_longest_match_wins() -> None:
    # "data science" must fuse before any shorter "data ..." pattern could.
    assert _tokens("data science team") == ("data science", "team")


def test_fused_phrase_replaces_constituents() -> None:
    # Replacement (not additive) fusion: constituents must not survive,
    # or partial unigram overlap would half-satisfy a canonical skill.
    assert _tokens("machine learning") == ("machine learning",)


def test_content_tokens_carry_fused_id() -> None:
    assert "machine learning" in _content_tokens("experiência em machine learning")


def test_cross_language_variants_share_token_stream() -> None:
    """Gupy-style equivalence: pt-BR and EN surfaces are the same tokens."""
    assert _content_tokens("aprendizado de máquina") == _content_tokens("machine learning")
    assert _content_tokens("banco de dados") == _content_tokens("database")


def test_variant_sequences_are_unique_across_canonicals() -> None:
    """Two canonicals must never claim the same canonical token sequence."""
    seen: dict[tuple[str, ...], str] = {}
    for canonical, variants in SKILL_PHRASES.items():
        for variant in variants:
            key = _canonical_tokens(variant)
            assert key, f"variant {variant!r} canonicalizes to nothing"
            assert key not in seen or seen[key] == canonical, (
                f"variant {variant!r} ({key}) claimed by both "
                f"{seen.get(key)!r} and {canonical!r}"
            )
            seen[key] = canonical


def test_multword_canonicals_list_themselves() -> None:
    """A multi-word canonical must be a variant of itself, or the English
    surface would never fuse while its translations do."""
    for canonical, variants in SKILL_PHRASES.items():
        if " " in canonical:
            assert canonical in variants, f"{canonical!r} missing self-variant"


def test_no_canonical_is_a_stopword() -> None:
    assert _STOPWORDS.isdisjoint(SKILL_PHRASES)


def test_load_skill_phrases_rejects_malformed_payload(tmp_path: Path) -> None:
    import json

    from job_tracker_api.domain.matching_phrases import load_skill_phrases

    bad = tmp_path / "phrases.json"
    bad.write_text(json.dumps({"version": 2, "phrases": {}}), encoding="utf-8")
    load_skill_phrases.cache_clear()
    with pytest.raises(ValueError, match="unsupported payload"):
        load_skill_phrases(bad)
    load_skill_phrases.cache_clear()


def test_load_skill_phrases_rejects_empty_phrases_object(tmp_path: Path) -> None:
    import json

    from job_tracker_api.domain.matching_phrases import load_skill_phrases

    bad = tmp_path / "phrases.json"
    bad.write_text(json.dumps({"version": 1, "phrases": {}}), encoding="utf-8")
    load_skill_phrases.cache_clear()
    with pytest.raises(ValueError, match="non-empty object"):
        load_skill_phrases(bad)
    load_skill_phrases.cache_clear()


def test_load_skill_phrases_accepts_path_override(tmp_path: Path) -> None:
    import json

    from job_tracker_api.domain.matching_phrases import load_skill_phrases

    good = tmp_path / "phrases.json"
    good.write_text(
        json.dumps({"version": 1, "phrases": {"test skill": ["test skill", "hs"]}}),
        encoding="utf-8",
    )
    load_skill_phrases.cache_clear()
    assert load_skill_phrases(good) == {"test skill": ("test skill", "hs")}
    load_skill_phrases.cache_clear()


def test_load_skill_phrases_rejects_non_string_variant(tmp_path: Path) -> None:
    import json

    from job_tracker_api.domain.matching_phrases import load_skill_phrases

    bad = tmp_path / "phrases.json"
    bad.write_text(
        json.dumps({"version": 1, "phrases": {"skill": ["skill", 42]}}),
        encoding="utf-8",
    )
    load_skill_phrases.cache_clear()
    with pytest.raises(ValueError, match="non-empty string"):
        load_skill_phrases(bad)
    load_skill_phrases.cache_clear()


def test_load_skill_phrases_rejects_non_list_variants(tmp_path: Path) -> None:
    import json

    from job_tracker_api.domain.matching_phrases import load_skill_phrases

    bad = tmp_path / "phrases.json"
    bad.write_text(
        json.dumps({"version": 1, "phrases": {"skill": "skill"}}),
        encoding="utf-8",
    )
    load_skill_phrases.cache_clear()
    with pytest.raises(ValueError, match="non-empty list"):
        load_skill_phrases(bad)
    load_skill_phrases.cache_clear()
