"""Match engine orchestration: algorithm dispatch and ensemble wiring.

Component math lives in ``test_matching_algorithms``/``test_matching_bm25``;
these assert ``score_match`` routes each ``MatchAlgorithm`` to the right
component and that the hybrid ensemble consumes ``bm25`` — not the
superseded ``tfidf`` cosine — at its configured weight.
"""

from __future__ import annotations

from collections import Counter

import pytest

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource
from job_tracker_api.domain.matching import MatchAlgorithm, score_match
from job_tracker_api.domain.matching_engine import _HYBRID_WEIGHTS, cosine
from job_tracker_api.domain.portfolio import (
    PortfolioBasics,
    PortfolioContent,
    SkillGroup,
)

from .matching_fixtures import BASELINE, _basics, _candidate, _job


class TestAlgorithmDispatch:
    def test_keyword_mode_returns_keyword_component(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.KEYWORD, BASELINE)
        assert result.score == result.components["keyword"]

    def test_tfidf_mode_returns_tfidf_component(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.TFIDF, BASELINE)
        assert result.score == result.components["tfidf"]

    def test_hybrid_mode_returns_weighted_ensemble(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        components = result.components
        expected = round(sum(_HYBRID_WEIGHTS[name] * components[name] for name in _HYBRID_WEIGHTS))
        assert result.score == expected

    def test_hybrid_ensemble_wires_bm25_not_tfidf(self) -> None:
        # Falsification: substituting the tfidf component at bm25's weight
        # must not reproduce the hybrid score when the components diverge.
        result = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        components = result.components
        if components["bm25"] == components["tfidf"]:
            return  # degenerate fixture: nothing to distinguish
        wrong = round(
            _HYBRID_WEIGHTS["keyword"] * components["keyword"]
            + _HYBRID_WEIGHTS["bm25"] * components["tfidf"]
            + _HYBRID_WEIGHTS["skill_coverage"] * components["skill_coverage"]
            + _HYBRID_WEIGHTS["phrases"] * components["phrases"]
        )
        assert result.score != wrong


class TestCandidateEvidenceWiring:
    """The keyword component consumes per-token candidate evidence."""

    @staticmethod
    def _job() -> JobDraft:
        return JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/ev",
            title="Platform Engineer",
            company="Acme",
            location="Remote",
            area=JobArea.BACKEND,
            level=JobLevel.SENIOR,
            description="",
            requirements=(
                Requirement(
                    text="Kubernetes",
                    classification=RequirementClassification.PROVEN,
                    weight=8,
                ),
            ),
        )

    @staticmethod
    def _basics() -> PortfolioBasics:
        return PortfolioBasics(full_name="C", headline="", subtitle="", location="")

    def test_declared_skill_outranks_prose_in_keyword_component(self) -> None:
        job = self._job()
        declared = PortfolioContent(
            basics=self._basics(),
            skill_groups=(SkillGroup(category="i", items=("Kubernetes",)),),
        )
        prose = PortfolioContent(
            basics=self._basics(),
            summary="Kubernetes clusters daily.",
        )
        kw_declared = score_match(job, declared, MatchAlgorithm.KEYWORD, BASELINE).components[
            "keyword"
        ]
        kw_prose = score_match(job, prose, MatchAlgorithm.KEYWORD, BASELINE).components["keyword"]
        assert kw_declared > kw_prose


class TestCandidateFieldWeighting:
    """Structured skill declarations outweigh prose mentions (B3)."""

    @staticmethod
    def _k8s_job() -> JobDraft:
        return JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/k8s",
            title="Platform Engineer",
            company="Acme",
            location="Remote",
            area=JobArea.BACKEND,
            level=JobLevel.SENIOR,
            description="",
            requirements=(
                Requirement(
                    text="Kubernetes",
                    classification=RequirementClassification.PROVEN,
                    weight=8,
                ),
            ),
        )

    @staticmethod
    def _declared() -> PortfolioContent:
        return PortfolioContent(
            basics=_basics(),
            skill_groups=(SkillGroup(category="infra", items=("Kubernetes",)),),
        )

    @staticmethod
    def _prose() -> PortfolioContent:
        return PortfolioContent(
            basics=_basics(),
            summary="Day-to-day work with Kubernetes clusters and Terraform.",
        )

    def test_structured_declaration_scores_higher_than_prose(self) -> None:
        job = self._k8s_job()
        declared = score_match(job, self._declared(), MatchAlgorithm.KEYWORD, BASELINE)
        prose = score_match(job, self._prose(), MatchAlgorithm.KEYWORD, BASELINE)
        assert declared.score > prose.score

    def test_prose_mention_still_counts_at_half_weight(self) -> None:
        job = self._k8s_job()
        result = score_match(job, self._prose(), MatchAlgorithm.KEYWORD, BASELINE)
        # 0.5 evidence clears the 0.5 match threshold but halves the score.
        assert result.requirements[0].matched is True
        assert result.requirements[0].score == 50

    def test_absence_scores_zero(self) -> None:
        job = self._k8s_job()
        candidate = PortfolioContent(basics=_basics(), summary="Nothing relevant.")
        result = score_match(job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        assert result.requirements[0].matched is False


class TestCosineEdgeCases:
    def test_empty_vocab_returns_zero(self) -> None:
        assert cosine(Counter(), Counter(), {}) == 0.0

    def test_zero_norm_side_returns_zero(self) -> None:
        assert cosine(Counter({"a": 1}), Counter(), {"a": 1.0}) == 0.0
        assert cosine(Counter(), Counter({"a": 1}), {"a": 1.0}) == 0.0

    def test_identical_vectors_score_one(self) -> None:
        tf = Counter({"a": 2, "b": 1})
        assert cosine(tf, tf, {"a": 1.0, "b": 1.0}) == pytest.approx(1.0)


class TestRequirementFamilyCoverage:
    """Requirement tokens count family-member evidence (matching_engine equivalence families)."""

    @staticmethod
    def _job(text: str) -> JobDraft:
        return JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/job/1",
            title="Backend Developer",
            company="Acme",
            location="Remote",
            area=JobArea.BACKEND,
            level=JobLevel.SENIOR,
            requirements=(
                Requirement(
                    text=text,
                    classification=RequirementClassification.UNPROVEN,
                    weight=5,
                ),
            ),
        )

    @staticmethod
    def _candidate(*skills: str) -> PortfolioContent:
        return PortfolioContent(
            basics=_basics(),
            skill_groups=(SkillGroup(category="db", items=skills),),
        )

    @staticmethod
    def _matched(job: JobDraft, candidate: PortfolioContent) -> bool:
        result = score_match(job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        return result.requirements[0].matched

    def test_nosql_requirement_matches_mongodb_evidence(self) -> None:
        assert self._matched(self._job("NoSQL databases"), self._candidate("MongoDB"))

    def test_sql_requirement_matches_postgresql_evidence(self) -> None:
        assert self._matched(self._job("SQL databases"), self._candidate("PostgreSQL"))

    def test_mongodb_does_not_satisfy_sql_requirement(self) -> None:
        assert not self._matched(self._job("SQL databases"), self._candidate("MongoDB"))

    def test_postgresql_does_not_satisfy_nosql_requirement(self) -> None:
        assert not self._matched(self._job("NoSQL databases"), self._candidate("PostgreSQL"))
