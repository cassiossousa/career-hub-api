"""Engine v2 tests: boilerplate exclusion, field weighting, phrases,
pt-BR lexicon/stemming, and the fixed skill-coverage basis."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource
from job_tracker_api.domain.matching import (
    MatchAlgorithm,
    score_match,
)
from job_tracker_api.domain.matching_extract import (
    _candidate_sections,
    _job_sections,
)
from job_tracker_api.domain.matching_text import _content_tokens, _tokens
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioContent,
    PortfolioLanguage,
    ProjectEntry,
    SkillGroup,
)
from job_tracker_api.domain.portfolio_languages import LanguageName

from .matching_fixtures import BASELINE, _basics, _candidate, _job


def _pt_job(
    description: str,
    *,
    title: str = "Vaga",
    requirements: tuple[Requirement, ...] = (),
) -> JobDraft:
    return JobDraft(
        source=JobSource.GUPY,
        url="https://example.com/pt",
        title=title,
        company="Acme",
        location="Remote",
        area=JobArea.BACKEND,
        level=JobLevel.MID,
        description=description,
        requirements=requirements,
    )


class TestBoilerplateExclusion:
    def test_benefits_section_tokens_do_not_enter_terms(self) -> None:
        job = _pt_job(
            "Vaga de dev.\n\nBenefícios\n- Plano de saúde premium odontológico\n"
            "- Vale alimentação restaurante academia\n\nSobre a empresa\n"
            "Somos líderes em inovação disruptiva mundial."
        )
        terms = _content_tokens(" ".join(_job_sections(job)))
        for noise in ("saude", "odontologico", "alimentacao", "academia", "inovacao"):
            assert noise not in terms

    def test_boilerplate_does_not_change_keyword_score(self) -> None:
        base = "Buscamos dev Python."
        with_boiler = base + (
            "\n\nBenefícios\n- Cesta básica mercado livre entrega\n"
            "- Plano odontológico familiar\n\nComo se candidatar\n"
            "Envie currículo atualizado."
        )
        job_a = _pt_job(base)
        job_b = _pt_job(with_boiler)
        score_a = score_match(job_a, _candidate(), MatchAlgorithm.KEYWORD, BASELINE).score
        score_b = score_match(job_b, _candidate(), MatchAlgorithm.KEYWORD, BASELINE).score
        assert score_a == score_b


class TestFieldWeighting:
    def test_title_match_outranks_body_match(self) -> None:
        candidate = PortfolioContent(
            basics=_basics(),
            skill_groups=(SkillGroup(category="x", items=("Kubernetes",)),),
        )
        title_job = JobDraft(
            source=JobSource.MANUAL,
            url="https://e.com/1",
            title="Kubernetes Administrator",
            company="A",
            location="R",
            area=JobArea.BACKEND,
            level=JobLevel.SENIOR,
            requirements=(
                Requirement(text="Python", classification=RequirementClassification.PROVEN),
            ),
        )
        body_job = JobDraft(
            source=JobSource.MANUAL,
            url="https://e.com/2",
            title="Platform Engineer",
            company="A",
            location="R",
            area=JobArea.BACKEND,
            level=JobLevel.MID,
            description="We use Kubernetes daily.",
            requirements=(
                Requirement(text="Python", classification=RequirementClassification.PROVEN),
            ),
        )
        kw_title = score_match(title_job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        kw_body = score_match(body_job, candidate, MatchAlgorithm.KEYWORD, BASELINE)
        assert kw_title.components["keyword"] > kw_body.components["keyword"]


class TestPhrases:
    def _job_with_req(self, req_text: str) -> JobDraft:
        return JobDraft(
            source=JobSource.MANUAL,
            url="https://e.com/p",
            title="ML Engineer",
            company="A",
            location="R",
            area=JobArea.DATA,
            level=JobLevel.MID,
            requirements=(
                Requirement(text=req_text, classification=RequirementClassification.PROVEN),
            ),
        )

    def _candidate_with_text(self, text: str) -> PortfolioContent:
        return PortfolioContent(
            basics=_basics(),
            experience=(
                ExperienceEntry(
                    company="A",
                    role="Eng",
                    location=None,
                    start="2020-01",
                    end=None,
                    bullets=(ExperienceBullet(text=text),),
                ),
            ),
        )

    def test_contiguous_phrase_scores_higher(self) -> None:
        job = self._job_with_req("machine learning")
        contiguous = self._candidate_with_text("Built machine learning pipelines")
        scattered = self._candidate_with_text("Machine vision and learning ops")
        score_contig = score_match(job, contiguous, MatchAlgorithm.HYBRID, BASELINE)
        score_scatter = score_match(job, scattered, MatchAlgorithm.HYBRID, BASELINE)
        assert score_contig.components["phrases"] > score_scatter.components["phrases"]

    def test_phrases_component_present(self) -> None:
        result = score_match(_job(), _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        assert "phrases" in result.components


class TestPtBrLexicon:
    def test_pt_en_role_alias_matches(self) -> None:
        job = _pt_job(
            "",
            title="Desenvolvedor Backend",
            requirements=(
                Requirement(
                    text="Desenvolvedor Python", classification=RequirementClassification.PROVEN
                ),
            ),
        )
        result = score_match(job, _candidate(), MatchAlgorithm.KEYWORD, BASELINE)
        assert result.requirements[0].matched is True

    def test_pt_plural_stemming(self) -> None:
        # -coes -> -cao, then the pt->en alias applies.
        assert _tokens("aplicacoes") == ("application",)
        assert _tokens("portugueses") == ("portuguese",)
        # English "-ses" plurals are untouched by the pt rules.
        assert _tokens("courses") == ("courses",)
        assert _content_tokens("não voce etc") == frozenset()

    def test_skill_alias_expansion(self) -> None:
        assert _tokens("programacao") == ("programming",)
        assert _tokens("nuvem") == ("cloud",)
        assert _tokens("pleno") == ("mid",)


class TestSkillCoverageBasis:
    def test_boilerplate_does_not_dilute_skill_basis(self) -> None:
        # Long generic body + one requirement the candidate fully has:
        # skill_coverage must reflect the requirement basis, not ~0.
        job = _pt_job(
            "Requisitos diversos.\n\n" + "Texto corporativo generico. " * 200,
            requirements=(
                Requirement(text="Python", classification=RequirementClassification.PROVEN),
            ),
        )
        result = score_match(job, _candidate(), MatchAlgorithm.HYBRID, BASELINE)
        assert result.components["skill_coverage"] > 0

    def test_no_requirements_falls_back_to_title_only(self) -> None:
        job = JobDraft(
            source=JobSource.MANUAL,
            url="https://e.com/nr",
            title="Python Developer",
            company="A",
            location="R",
            area=JobArea.BACKEND,
            level=JobLevel.MID,
            description="x " * 500,
        )
        candidate = PortfolioContent(
            basics=PortfolioBasics(full_name="C", headline="Dev", subtitle="", location=""),
            skill_groups=(SkillGroup(category="x", items=("Python",)),),
        )
        result = score_match(job, candidate, MatchAlgorithm.HYBRID, BASELINE)
        # Title basis {python, developer}: python hits, developer misses.
        assert result.components["skill_coverage"] == 50


class TestCandidateSide:
    def test_portfolio_languages_and_project_topics_extracted(self) -> None:
        candidate = PortfolioContent(
            basics=_basics(),
            languages=(
                PortfolioLanguage(
                    language=LanguageName.ENGLISH,
                    proficiency="fluent",
                ),
            ),
            projects=(
                ProjectEntry(
                    slug="p",
                    title="P",
                    summary="A project",
                    technologies=(),
                    topics=("machine learning",),
                ),
            ),
        )
        result = score_match(_job(), candidate, MatchAlgorithm.HYBRID, BASELINE)
        candidate_terms = _content_tokens(" ".join(_candidate_sections(candidate)))
        assert "english" in candidate_terms
        assert "machine" in candidate_terms
        assert "learning" in candidate_terms
        assert result.score > 0
