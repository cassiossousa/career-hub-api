"""Emphasis-aware requirement extraction: markdown bold + parser terms."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import (
    JobDraft,
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import (
    REQUIREMENTS_MAX_COUNT,
    JobArea,
    JobLevel,
    JobSource,
)
from job_tracker_api.domain.matching import MatchAlgorithm, score_match
from job_tracker_api.domain.portfolio import PortfolioContent, SkillGroup
from job_tracker_api.domain.requirement_emphasis import (
    _EMPHASIS_MAX_ITEMS,
    EMPHASIS_WEIGHT,
    extract_requirements,
    merge_emphasis_terms,
)
from job_tracker_api.domain.requirement_extract import REQUIRED_SECTION_WEIGHT

from .matching_fixtures import BASELINE, _basics


class TestMarkdownEmphasis:
    def test_bolded_bullet_promotes_to_emphasis_weight(self) -> None:
        reqs = extract_requirements(
            "Dev", "Requisitos\n- **Python 3.11+**\n- Experiência com FastAPI\n"
        )
        by_text = {r.text: r.weight for r in reqs}
        assert by_text == {"Python 3.11+": EMPHASIS_WEIGHT, "Experiência com FastAPI": 7}

    def test_bolded_term_outside_sections_appended_at_emphasis_weight(self) -> None:
        reqs = extract_requirements("Dev", "Buscamos alguém com **Kubernetes** em produção.\n")
        assert [(r.text, r.weight) for r in reqs] == [("Kubernetes", EMPHASIS_WEIGHT)]

    def test_double_underscore_emphasis_recognized(self) -> None:
        reqs = extract_requirements("Dev", "Precisamos de __Rust__ no dia a dia.\n")
        assert [(r.text, r.weight) for r in reqs] == [("Rust", EMPHASIS_WEIGHT)]

    def test_emphasis_inside_excluded_section_ignored(self) -> None:
        reqs = extract_requirements(
            "Dev", "Benefícios\n- **Vale-refeição**\n- **Plano de saúde**\n"
        )
        assert reqs == ()

    def test_emphasis_dedupes_across_lines(self) -> None:
        reqs = extract_requirements(
            "Dev", "Usamos **Python** aqui. Também **python** everywhere.\n"
        )
        assert [r.text for r in reqs] == ["Python"]

    def test_heading_like_emphasis_ignored(self) -> None:
        reqs = extract_requirements("Dev", "**Requisitos**\n- Python\n")
        assert [(r.text, r.weight) for r in reqs] == [("Python", REQUIRED_SECTION_WEIGHT)]

    def test_item_text_strips_emphasis_markers(self) -> None:
        reqs = extract_requirements("Dev", "Requisitos\n- **Python** avançado\n")
        texts = [r.text for r in reqs]
        assert all("**" not in t and "__" not in t for t in texts)
        assert "Python avançado" in texts


def _req(text: str, weight: int) -> Requirement:
    return Requirement(
        text=text,
        classification=RequirementClassification.UNPROVEN,
        weight=weight,
    )


class TestMergeEmphasisTerms:
    def test_appends_unseen_terms_at_emphasis_weight(self) -> None:
        merged = merge_emphasis_terms((_req("Python", 7),), ("Kubernetes", "Terraform"))
        assert [(r.text, r.weight) for r in merged] == [
            ("Python", 7),
            ("Kubernetes", EMPHASIS_WEIGHT),
            ("Terraform", EMPHASIS_WEIGHT),
        ]

    def test_promotes_matching_requirement_instead_of_duplicating(self) -> None:
        merged = merge_emphasis_terms((_req("Python", 7),), ("python",))
        assert [(r.text, r.weight) for r in merged] == [("Python", EMPHASIS_WEIGHT)]

    def test_empty_inputs_are_stable(self) -> None:
        assert merge_emphasis_terms((), ()) == ()
        base = (_req("Go", 3),)
        assert merge_emphasis_terms(base, ()) == base

    def test_invalid_terms_are_skipped(self) -> None:
        merged = merge_emphasis_terms((_req("Python", 7),), ("x", "Requisitos", "Kubernetes"))
        assert [(r.text, r.weight) for r in merged] == [
            ("Python", 7),
            ("Kubernetes", EMPHASIS_WEIGHT),
        ]

    def test_emphasis_items_capped(self) -> None:
        terms = tuple(f"termo{i}" for i in range(_EMPHASIS_MAX_ITEMS + 5))
        merged = merge_emphasis_terms((), terms)
        assert len(merged) == _EMPHASIS_MAX_ITEMS

    def test_full_requirement_list_skips_emphasis_append(self) -> None:
        base = tuple(_req(f"item{i}", 7) for i in range(REQUIREMENTS_MAX_COUNT))
        merged = merge_emphasis_terms(base, ("Kubernetes",))
        assert len(merged) == REQUIREMENTS_MAX_COUNT
        # A bolded existing item still promotes even at the cap.
        capped = (_req("Python", 7), *base[: REQUIREMENTS_MAX_COUNT - 1])
        bolded = merge_emphasis_terms(capped, ("Python",))
        assert bolded[0].weight == EMPHASIS_WEIGHT


class TestEmphasisScore:
    """End-to-end: emphasis weight must change the match score."""

    def _draft(self, weight: int) -> JobDraft:
        return JobDraft(
            source=JobSource.MANUAL,
            url="https://e.com/em",
            title="Platform Engineer",
            company="A",
            location="R",
            area=JobArea.BACKEND,
            level=JobLevel.MID,
            description="We run Kubernetes in production.",
            requirements=(
                _req("Kubernetes", weight),
                _req("Rust", REQUIRED_SECTION_WEIGHT),
            ),
        )

    def _k8s_candidate(self) -> PortfolioContent:
        return PortfolioContent(
            basics=_basics(),
            skill_groups=(SkillGroup(category="x", items=("Kubernetes",)),),
        )

    def test_matching_emphasized_term_scores_strictly_higher(self) -> None:
        """Falsification: a resume matching the bolded/required term must
        outrank one matching only ordinary wording."""
        emphasized = score_match(
            self._draft(EMPHASIS_WEIGHT), self._k8s_candidate(), MatchAlgorithm.KEYWORD, BASELINE
        )
        plain = score_match(
            self._draft(REQUIRED_SECTION_WEIGHT),
            self._k8s_candidate(),
            MatchAlgorithm.KEYWORD,
            BASELINE,
        )
        assert emphasized.score > plain.score


def test_key_term_weight_sits_between_required_and_emphasis() -> None:
    from job_tracker_api.domain.requirement_emphasis import (
        EMPHASIS_WEIGHT,
        KEY_TERM_WEIGHT,
    )
    from job_tracker_api.domain.requirement_extract import REQUIRED_SECTION_WEIGHT

    assert REQUIRED_SECTION_WEIGHT < KEY_TERM_WEIGHT < EMPHASIS_WEIGHT
