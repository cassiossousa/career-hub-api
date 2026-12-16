"""BM25-lite saturation scoring for match (matching_bm25).

Replaces the degenerate per-pair cosine with Robertson BM25 term
saturation + document-length normalization (research C3): repeated
terms cannot linearly inflate a score, and dense short sections beat
padded long ones. Deterministic, stdlib-only, fraction in [0, 1).
"""

from __future__ import annotations

from job_tracker_api.domain.matching_engine import bm25_fraction


def test_empty_inputs_score_zero() -> None:
    assert bm25_fraction([], ["anything"]) == 0.0
    assert bm25_fraction(["job text"], []) == 0.0
    assert bm25_fraction([""], [""]) == 0.0


def test_full_overlap_scores_high() -> None:
    frac = bm25_fraction(
        ["python django rest api"],
        ["python django rest api developer"],
    )
    assert frac > 0.3


def test_no_overlap_scores_zero() -> None:
    assert bm25_fraction(["python django"], ["gardening cooking"]) == 0.0


def test_term_saturation_bounds_repetition() -> None:
    # Query {alpha, beta}: a doc repeating only alpha 20x must not beat
    # a doc covering both terms once — saturation, not raw frequency.
    saturated = bm25_fraction(["alpha beta"], ["alpha " * 20])
    covered = bm25_fraction(["alpha beta"], ["alpha beta"])
    assert covered > saturated


def test_length_normalization_prefers_dense_sections() -> None:
    # Length norm is relative to the candidate corpus average, so the
    # comparison needs a shared distractor doc in both calls: padding
    # the matching doc must lower its score, not just its own average.
    job = ["kubernetes docker terraform"]
    distractor = ["gamma delta epsilon zeta"]
    dense = bm25_fraction(job, ["kubernetes docker terraform", *distractor])
    padded = bm25_fraction(job, ["kubernetes docker terraform " + "filler " * 20, *distractor])
    assert dense > padded


def test_best_section_wins() -> None:
    # Coverage concentrated in one section beats the same terms smeared
    # across many thin sections (max-over-docs semantics).
    job = ["python django postgres"]
    concentrated = ["python django postgres", "unrelated note"]
    smeared = ["python", "django", "postgres"]
    assert bm25_fraction(job, concentrated) > bm25_fraction(job, smeared)


def test_cross_language_phrase_matches() -> None:
    # Canonical phrase fusion: pt-BR and EN surfaces yield identical
    # token streams, so they must score identically and positively.
    job = ["machine learning engineer"]
    pt = bm25_fraction(job, ["aprendizado de máquina"])
    en = bm25_fraction(job, ["machine learning"])
    assert pt == en
    assert pt > 0.0


def test_deterministic() -> None:
    job = ["python django"]
    cand = ["python django developer", "django rest"]
    assert bm25_fraction(job, cand) == bm25_fraction(job, cand)


def test_blank_job_texts_score_zero() -> None:
    """Whitespace-only job input yields no query terms."""
    assert bm25_fraction(["", "   "], ["python developer"]) == 0.0


def test_doc_score_empty_document_scores_zero() -> None:
    from collections import Counter

    from job_tracker_api.domain.matching_engine import _doc_score

    assert _doc_score(frozenset({"python"}), Counter(), {}, 1.0) == 0.0
