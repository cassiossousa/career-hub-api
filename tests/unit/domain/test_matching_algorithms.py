"""Match scoring algorithm tests: keyword breakdown and hybrid ensemble."""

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
    ExperienceBullet,
    ExperienceEntry,
    PortfolioContent,
    SkillGroup,
)

from .matching_fixtures import (
    BASELINE,
    _basics,
    _candidate,
    _job,
    _resume,
)


class TestKeywordAlgorithm:
    def test_requirement_breakdown(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.KEYWORD, BASELINE)
        by_text = {req.text: req for req in result.requirements}
        assert by_text["Python"].matched is True
        assert by_text["Kubernetes"].matched is False
        assert by_text["Python"].weight == 8
        assert by_text["Kubernetes"].weight == 4

    def test_matched_and_missing_terms(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.KEYWORD, BASELINE)
        assert "python" in result.matched_terms
        assert "kubernetes" in result.missing_terms
        assert "postgresql" in result.matched_terms

    def test_alias_normalization(self) -> None:
        job = JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/job/2",
            title="Frontend Dev",
            company="Acme",
            location="Remote",
            area=JobArea.FRONTEND,
            level=JobLevel.MID,
            requirements=(
                Requirement(
                    text="JS and K8s",
                    classification=RequirementClassification.PROVEN,
                ),
            ),
        )
        candidate = PortfolioContent(
            basics=_basics(),
            skill_groups=(
                SkillGroup(
                    category="frontend",
                    items=("JavaScript", "Kubernetes"),
                ),
            ),
        )
        result = score_match(job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        assert result.requirements[0].matched is True

    def test_accent_folding(self) -> None:
        job = JobDraft(
            source=JobSource.MANUAL,
            url="https://example.com/job/3",
            title="Analyst",
            company="Acme",
            location="Remote",
            area=JobArea.DATA,
            level=JobLevel.MID,
            requirements=(
                Requirement(
                    text="Análise de dados",
                    classification=RequirementClassification.PROVEN,
                ),
            ),
        )
        candidate = PortfolioContent(
            basics=_basics(),
            experience=(
                ExperienceEntry(
                    company="Acme",
                    role="Data Analyst",
                    location=None,
                    start="2023-01",
                    end=None,
                    bullets=(ExperienceBullet(text="Analise de dados em SQL"),),
                ),
            ),
        )
        result = score_match(job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        assert result.requirements[0].matched is True


class TestHybridAlgorithm:
    def test_weighted_ensemble(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        components = result.components
        expected = round(
            0.45 * components["keyword"]
            + 0.20 * components["tfidf"]
            + 0.15 * components["skill_coverage"]
            + 0.20 * components["phrases"]
        )
        assert result.score == expected
        assert result.algorithm is MatchAlgorithm.HYBRID

    def test_resume_candidate_scores(self) -> None:
        result = score_match(_job(), _resume(), MatchAlgorithm.HYBRID, BASELINE)
        assert 0 < result.score <= 100
        assert result.baseline is BASELINE
