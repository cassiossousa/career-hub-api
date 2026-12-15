"""Deterministic match scoring: determinism, bounds, and edge cases."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    JobArea,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.matching import (
    MatchAlgorithm,
    score_match,
)
from job_tracker_api.domain.portfolio import (
    PortfolioBasics,
    PortfolioContent,
)

from .matching_fixtures import (
    BASELINE,
    _candidate,
    _job,
)


class TestDeterminism:
    def test_same_input_same_result(self) -> None:
        first = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        second = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        assert first == second

    def test_score_bounds(self) -> None:
        for algorithm in MatchAlgorithm:
            result = score_match(_job(), _candidate(), algorithm, BASELINE)
            assert 0 <= result.score <= 100
            assert set(result.components) == {
                "keyword",
                "tfidf",
                "bm25",
                "skill_coverage",
                "phrases",
            }


class TestEdgeCases:
    def test_disjoint_documents_score_zero(self) -> None:
        job = JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/job/9",
            title="Quantum Physicist",
            company="Zebra Corp",
            location="Remote",
            area=JobArea.OTHER,
            level=JobLevel.SENIOR,
            description="Chromodynamics lattice research",
            requirements=(
                Requirement(
                    text="Quantum chromodynamics",
                    classification=RequirementClassification.PROVEN,
                ),
            ),
        )
        candidate = PortfolioContent(
            basics=PortfolioBasics(
                full_name="Cassio",
                headline="Pastry chef",
                subtitle="Bakes bread",
                location="Brazil",
            ),
        )
        for algorithm in MatchAlgorithm:
            result = score_match(job, candidate, algorithm, BASELINE)
            assert result.score == 0
            assert result.missing_terms
            assert not result.matched_terms

    def test_job_without_requirements_uses_term_coverage(self) -> None:
        job = JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/job/10",
            title="Python Developer",
            company="Acme",
            location="Remote",
            area=JobArea.BACKEND,
            level=JobLevel.MID,
        )
        result = score_match(job, _candidate(), MatchAlgorithm.KEYWORD, BASELINE)
        assert result.requirements == ()
        assert result.score > 0
