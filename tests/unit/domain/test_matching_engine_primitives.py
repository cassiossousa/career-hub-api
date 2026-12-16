"""Exact-value tests for match-engine scoring primitives.

Behavioral coverage lives in ``test_matching_algorithms``/``test_matching_bm25``;
these pin the arithmetic itself (fractions, IDF, BM25 saturation, coverage
weights) so constant and operator mutants cannot hide.
"""

from __future__ import annotations

import math
from collections import Counter

import pytest

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource
from job_tracker_api.domain.matching_engine import (
    _doc_score,
    _fraction,
    _idf,
    _keyword_components,
    _phrase_coverage,
    _reported_terms,
    _skill_coverage,
    _to_score,
    _weighted_term_coverage,
    cosine,
    tfidf_vectors,
)


def test_fraction_exact_values() -> None:
    assert _fraction(1, 2) == 0.5
    assert _fraction(0, 3) == 0.0
    assert _fraction(4, 0) == 0.0
    assert _fraction(2, 3) == pytest.approx(2 / 3)


def test_to_score_maps_ends_and_midpoint() -> None:
    assert _to_score(0.0) == 0
    assert _to_score(1.0) == 100
    assert _to_score(0.5) == 50
    assert _to_score(0.25) == 25


def test_idf_exact_values() -> None:
    idf = _idf(Counter({"aaa": 2, "bbb": 1}), 4)
    assert idf["aaa"] == pytest.approx(math.log(2))
    assert idf["bbb"] == pytest.approx(math.log(1 + 3.5 / 1.5))


def test_doc_score_saturation_and_length_norm() -> None:
    # doc_len=2, avg_len=4 -> length_norm = 1.2*(0.25+0.75*0.5) = 0.75
    # saturated = 2*2.2/(2+0.75) = 1.6 -> score = idf*1.6
    score = _doc_score(
        frozenset({"aaa"}),
        Counter({"aaa": 2}),
        {"aaa": math.log(2)},
        4.0,
    )
    assert score == pytest.approx(math.log(2) * 1.6)


def test_doc_score_skips_absent_query_terms() -> None:
    only_alpha = _doc_score(
        frozenset({"aaa"}),
        Counter({"aaa": 1}),
        {"aaa": 1.0, "bbb": 5.0},
        1.0,
    )
    both = _doc_score(
        frozenset({"aaa", "bbb"}),
        Counter({"aaa": 1}),
        {"aaa": 1.0, "bbb": 5.0},
        1.0,
    )
    assert both == pytest.approx(only_alpha)


def test_weighted_term_coverage_exact() -> None:
    coverage = _weighted_term_coverage(
        (
            (frozenset({"aaa", "bbb"}), 3.0),
            (frozenset({"ccc"}), 1.0),
        ),
        {"aaa": 1.0, "bbb": 0.5, "ccc": 1.0},
    )
    # numerator = 3*(1.0+0.5) + 1*1.0 = 5.5; denominator = 3*2 + 1 = 7
    assert coverage == pytest.approx(5.5 / 7)


def test_weighted_term_coverage_empty_is_zero() -> None:
    assert _weighted_term_coverage((), {"aaa": 1.0}) == 0.0
    assert _weighted_term_coverage(((frozenset(), 2.0),), {"aaa": 1.0}) == 0.0


def _job(
    *,
    title: str = "Zebra",
    description: str = "",
    requirements: tuple[Requirement, ...] = (),
) -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title=title,
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.MID,
        description=description,
        requirements=requirements,
    )


def _req(text: str, weight: int = 1) -> Requirement:
    return Requirement(
        text=text,
        classification=RequirementClassification.PROVEN,
        weight=weight,
    )


def test_skill_coverage_against_requirement_terms() -> None:
    job = _job(requirements=(_req("zebra yak wombat"),))
    assert _skill_coverage(job, frozenset({"zebra", "yak"})) == pytest.approx(2 / 3)


def test_skill_coverage_falls_back_to_title() -> None:
    job = _job(title="Zebra Quokka")
    assert _skill_coverage(job, frozenset({"zebra"})) == 0.5


def test_phrase_coverage_exact_fraction() -> None:
    # Title yields bigrams (zebra,yak),(yak,wombat) and trigram (z,y,w).
    job = _job(title="Zebra Yak Wombat")
    assert _phrase_coverage(job, ["zebra yak"]) == pytest.approx(1 / 3)
    assert _phrase_coverage(job, ["zebra yak wombat"]) == 1.0
    assert _phrase_coverage(job, ["unrelated words"]) == 0.0


def test_reported_terms_orders_by_frequency_then_name() -> None:
    job = _job(
        title="Zebra",
        description="We love zebra quokka numbat combos.",
    )
    matched, missing = _reported_terms(job, frozenset({"zebra", "quokka"}))
    assert matched == ("zebra", "quokka")
    assert missing == tuple(sorted(missing))


def test_reported_terms_capped_at_max() -> None:
    extra = " ".join(f"tok{i:03d}" for i in range(105))
    job = _job(description=f"Skills include {extra} daily.")
    matched, missing = _reported_terms(job, frozenset())
    assert len(matched) + len(missing) == 100


def test_keyword_components_exact_blend() -> None:
    job = _job(
        title="Zebra",
        requirements=(_req("zebra yak", weight=10),),
    )
    score, matches = _keyword_components(job, {"zebra": 1.0, "yak": 0.5})
    # req frac = (1.0 + 0.5)/2 = 0.75; req_cov = 0.75; kw_cov = 1.0
    assert score == pytest.approx(0.6 * 0.75 + 0.4 * 1.0)
    assert len(matches) == 1
    assert matches[0].matched is True
    assert matches[0].score == 75


def test_keyword_components_zero_evidence() -> None:
    job = _job(requirements=(_req("zebra yak"),))
    score, matches = _keyword_components(job, {})
    assert score == 0.0
    assert matches[0].matched is False
    assert matches[0].score == 0


def test_tfidf_vectors_exact_idf_and_counts() -> None:
    job_tf, cand_tf, idf = tfidf_vectors(["zebra yak"], ["zebra"])
    assert job_tf == Counter({"zebra": 1, "yak": 1})
    assert cand_tf == Counter({"zebra": 1})
    assert idf["zebra"] == pytest.approx(math.log(2))
    assert idf["yak"] == pytest.approx(math.log(3))


def test_cosine_partial_overlap_exact() -> None:
    # dot = 1*1*1.0 = 1; job_norm = 1+1 = 2; cand_norm = 1 -> 1/sqrt(2)
    value = cosine(
        Counter({"aaa": 1, "bbb": 1}),
        Counter({"aaa": 1}),
        {"aaa": 1.0, "bbb": 1.0},
    )
    assert value == pytest.approx(1 / math.sqrt(2))
