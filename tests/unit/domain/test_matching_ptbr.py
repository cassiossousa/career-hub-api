"""pt-BR lexicon/stemming tests for the match engine (split from test_matching_v2)."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.matching import (
    MatchAlgorithm,
    score_match,
)
from job_tracker_api.domain.matching_text import _content_tokens, _tokens

from .matching_fixtures import BASELINE, _candidate, _pt_job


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
