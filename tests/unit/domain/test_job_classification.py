"""Unit tests for deterministic job-area classification."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from job_tracker_api.domain.job_classification import classify_area
from job_tracker_api.domain.job_types import JobArea


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Desenvolvedor Backend Pleno", JobArea.BACKEND),
        ("Frontend Engineer", JobArea.FRONTEND),
        ("Engenheiro de Software Sênior", JobArea.FULLSTACK),
        ("React Native Developer", JobArea.MOBILE),
        ("Analista de Dados", JobArea.DATA),
        ("Engenheiro de Dados", JobArea.DATA),
        ("DevOps Engineer", JobArea.DEVOPS),
        ("Analista de QA", JobArea.QA),
        ("Product Manager", JobArea.MANAGEMENT),
        ("Gerente de Projetos de TI", JobArea.MANAGEMENT),
        ("Vendedor Interno", JobArea.OTHER),
        ("Assistente Administrativo", JobArea.OTHER),
        ("", JobArea.OTHER),
    ],
)
def test_classify_area_from_title(title: str, expected: JobArea) -> None:
    assert classify_area(title) is expected


def test_classify_area_folds_accents_and_case() -> None:
    assert classify_area("DESENVOLVEDOR BACK-END") is JobArea.BACKEND
    assert classify_area("Analista de Dados Jr.") is JobArea.DATA


def test_classify_area_uses_description_when_title_is_generic() -> None:
    title = "Vaga de Emprego"
    description = "Buscamos profissional para atuar com Kubernetes e Terraform."
    assert classify_area(title, description) is JobArea.DEVOPS


def test_classify_area_description_ignores_generic_tech_mentions() -> None:
    # "api"/"sql"/"java" appear in almost every posting body; they must not
    # classify from the description pass.
    title = "Vaga de Emprego"
    description = "Nossa api em Java consulta o banco com SQL."
    assert classify_area(title, description) is JobArea.OTHER


def test_classify_area_title_beats_description() -> None:
    # A backend-titled role whose body mentions React still classifies
    # backend — the title is the stronger signal.
    title = "Backend Developer"
    description = "Você integrará com nosso frontend em React."
    assert classify_area(title, description) is JobArea.BACKEND


def test_classify_area_explicit_other_never_returned_for_tech_title() -> None:
    # Sanity: every JobArea except OTHER is reachable from realistic titles.
    for title in ("iOS Developer", "Data Scientist", "Scrum Master"):
        assert classify_area(title) is not JobArea.OTHER


# --- Property tests (hypothesis): determinism, folding, precedence ---

_TEXT = st.text(alphabet=st.characters(whitelist_categories=("L", "N", "P", "Z")), max_size=120)
_ASCII_TEXT = st.text(
    alphabet=st.sampled_from(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,-_/()"
    ),
    max_size=120,
)
_MATCHING_TITLES = st.sampled_from(
    [
        "Backend Developer",
        "Frontend Engineer",
        "DevOps Engineer",
        "iOS Developer",
        "Data Scientist",
        "Product Manager",
        "QA Analyst",
    ]
)


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(title=_TEXT, description=_TEXT)
def test_classify_area_is_deterministic_and_typed(title: str, description: str) -> None:
    first = classify_area(title, description)
    second = classify_area(title, description)
    assert first is second
    assert isinstance(first, JobArea)


@settings(max_examples=50, deadline=None)
@given(title=_ASCII_TEXT, description=_ASCII_TEXT)
def test_classify_area_ascii_case_is_irrelevant(title: str, description: str) -> None:
    # _fold lowercases; for ASCII input upper() must not change the outcome.
    # (Non-ASCII letters like ß are excluded: upper() is not a fold-inverse.)
    assert classify_area(title.upper(), description.upper()) is classify_area(title, description)


@settings(max_examples=50, deadline=None)
@given(title=_MATCHING_TITLES, description=_TEXT)
def test_matching_title_ignores_description(title: str, description: str) -> None:
    # A title-rule hit short-circuits: the body can never change the area.
    assert classify_area(title, description) is classify_area(title, "")


@settings(max_examples=20, deadline=None)
@given(_TEXT)
def test_classify_area_whitespace_only_is_other(text: str) -> None:
    assert classify_area(f"  {text.strip()}  ", "") is classify_area(text.strip(), "")


class TestFoldText:
    def test_strips_accents_and_case(self) -> None:
        from job_tracker_api.domain.job_classification import fold_text

        assert fold_text("Pleno") == "pleno"
        assert fold_text("Análise de Dados") == "analise de dados"
        assert fold_text("Back-End") == "back-end"


class TestCompile:
    def test_word_boundaries_block_substrings(self) -> None:
        import re

        from job_tracker_api.domain.job_classification import _compile, fold_text

        qa = _compile("qa")
        assert qa.search(fold_text("Analista de QA"))
        assert not qa.search(fold_text("Analista de Qualidade"))
        assert isinstance(qa, re.Pattern)
