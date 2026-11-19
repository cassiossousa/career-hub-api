"""Deterministic match scoring: algorithms, aliases, determinism, bounds."""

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
    MatchBaseline,
    MatchBaselineKind,
    score_match,
)
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioContent,
    ProjectEntry,
    SkillCategory,
    SkillGroup,
)
from job_tracker_api.domain.resumes import ResumeContent


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Cassio",
        headline="Backend developer",
        subtitle="Builds APIs",
        username="cassi",
        location="Brazil",
    )


def _candidate() -> PortfolioContent:
    return PortfolioContent(
        basics=_basics(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Backend Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(
                    ExperienceBullet(
                        text="Built REST APIs in Python and FastAPI",
                        skills=("Python", "FastAPI"),
                    ),
                ),
            ),
        ),
        skill_groups=(
            SkillGroup(
                category=SkillCategory.BACKEND,
                items=("Python", "TypeScript", "PostgreSQL"),
            ),
        ),
        projects=(
            ProjectEntry(
                slug="api-service",
                title="API service",
                summary="REST API in Python",
                technologies=("Python", "FastAPI"),
                topics=("backend",),
            ),
        ),
    )


def _resume() -> ResumeContent:
    return ResumeContent(
        locale="en",
        summary="Backend developer focused on Python APIs",
        basics=_basics(),
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Backend Engineer",
                location=None,
                start="2023-01",
                end=None,
                bullets=(
                    ExperienceBullet(
                        text="Built REST APIs in Python",
                        skills=("Python",),
                    ),
                ),
            ),
        ),
        skill_groups=(SkillGroup(category=SkillCategory.BACKEND, items=("Python", "PostgreSQL")),),
    )


def _job() -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/job/1",
        title="Senior Backend Developer",
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.SENIOR,
        description="We need a backend developer. Stack: Python, FastAPI, PostgreSQL.",
        requirements=(
            Requirement(
                text="Python",
                classification=RequirementClassification.PROVEN,
                weight=8,
            ),
            Requirement(
                text="Kubernetes",
                classification=RequirementClassification.UNPROVEN,
                weight=4,
            ),
        ),
    )


BASELINE = MatchBaseline(kind=MatchBaselineKind.RESUME, locale="en")


class TestDeterminism:
    def test_same_input_same_result(self) -> None:
        first = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        second = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        assert first == second

    def test_score_bounds(self) -> None:
        for algorithm in MatchAlgorithm:
            result = score_match(_job(), _candidate(), algorithm, BASELINE)
            assert 0 <= result.score <= 100
            assert set(result.components) == {"keyword", "tfidf", "skill_coverage"}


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
                    category=SkillCategory.FRONTEND,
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
            0.5 * components["keyword"]
            + 0.3 * components["tfidf"]
            + 0.2 * components["skill_coverage"]
        )
        assert result.score == expected
        assert result.algorithm is MatchAlgorithm.HYBRID

    def test_resume_candidate_scores(self) -> None:
        result = score_match(_job(), _resume(), MatchAlgorithm.HYBRID, BASELINE)
        assert 0 < result.score <= 100
        assert result.baseline is BASELINE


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
                username="cassi",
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
