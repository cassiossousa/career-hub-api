"""Unit tests for deterministic job-area classification."""

from __future__ import annotations

import pytest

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
