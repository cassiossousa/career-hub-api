"""Tests for deterministic requirement-section extraction."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import RequirementClassification
from job_tracker_api.domain.requirement_extract import (
    _heading_key_valid,
    _looks_like_heading,
    extract_requirements,
)

_PT_DESCRIPTION = """\
Sobre a empresa
Somos uma fintech em crescimento.

Responsabilidades
- Desenvolver APIs em Python
- Escrever testes automatizados

Requisitos
- Python 3.11+
- Experiência com FastAPI
- Inglês intermediário

Diferenciais
- Kubernetes
- Inglês avançado

Benefícios
- Vale-refeição
"""

_EN_DESCRIPTION = """\
What you'll do
Build things.

Requirements
* 3+ years of experience
* TypeScript and React

Nice to have
- GraphQL

About us
We are great.
"""


def test_pt_sections_extract_weighted_requirements() -> None:
    reqs = extract_requirements("Dev Backend", _PT_DESCRIPTION)
    texts = [r.text for r in reqs]
    assert texts == [
        "Python 3.11+",
        "Experiência com FastAPI",
        "Inglês intermediário",
        "Kubernetes",
        "Inglês avançado",
    ]
    assert [r.weight for r in reqs[:3]] == [7, 7, 7]
    assert [r.weight for r in reqs[3:]] == [3, 3]
    assert all(r.classification is RequirementClassification.UNPROVEN for r in reqs)


def test_en_sections_extract_bullets() -> None:
    reqs = extract_requirements("Frontend Engineer", _EN_DESCRIPTION)
    assert [r.text for r in reqs] == [
        "3+ years of experience",
        "TypeScript and React",
        "GraphQL",
    ]
    assert reqs[2].weight == 3


def test_excluded_and_responsibility_sections_contribute_nothing() -> None:
    reqs = extract_requirements(
        "Dev",
        "Responsabilidades\n- Fazer coisas\n\nBenefícios\n- VR\n",
    )
    assert reqs == ()


def test_description_without_sections_yields_nothing() -> None:
    assert extract_requirements("Dev", "Uma descrição corrida sem seções.\n") == ()


def test_empty_description() -> None:
    assert extract_requirements("Dev", "") == ()


def test_heading_variants_recognized() -> None:
    for heading in ("Requisitos:", "**Requisitos**", "REQUISITOS", "Requirements"):
        reqs = extract_requirements("Dev", f"{heading}\n- Python\n")
        assert [r.text for r in reqs] == ["Python"], heading


def test_item_length_bounds() -> None:
    reqs = extract_requirements("Dev", "Requisitos\n- ab\n- " + "x" * 400 + "\n- ok item\n")
    assert [r.text for r in reqs] == ["ok item"]


def test_item_length_boundaries_are_inclusive() -> None:
    reqs = extract_requirements("Dev", "Requisitos\n- abcd\n- " + "x" * 300 + "\n")
    assert [r.text for r in reqs] == ["abcd", "x" * 300]


def test_item_text_strips_dash_characters() -> None:
    reqs = extract_requirements("Dev", "Requisitos\n- \u2013 Python \u2013\n")
    assert [r.text for r in reqs] == ["Python"]


class TestHeadingHelpers:
    def test_heading_key_validity_bounds(self) -> None:
        assert _heading_key_valid("x" * 80)
        assert not _heading_key_valid("x" * 81)
        assert not _heading_key_valid("has.period")
        assert not _heading_key_valid("has;semi")
        assert not _heading_key_valid("")

    def test_unknown_heading_needs_title_case_or_hash(self) -> None:
        assert _looks_like_heading("Some Heading", "some heading")
        assert not _looks_like_heading("some heading", "some heading")
        assert _looks_like_heading("# note", "note")

    def test_heading_word_count_boundary(self) -> None:
        six_words = "One Two Three Four Five Six"
        seven_words = "One Two Three Four Five Six Seven"
        assert _looks_like_heading(six_words, "one two three four five six")
        assert not _looks_like_heading(seven_words, "one two three four five six seven")


def test_max_items_bounded() -> None:
    body = "Requisitos\n" + "".join(f"- item {i}\n" for i in range(60))
    reqs = extract_requirements("Dev", body)
    assert len(reqs) == 20


def test_legal_boilerplate_section_yields_nothing() -> None:
    reqs = extract_requirements(
        "Dev",
        "Equal Opportunity Employer\n- We celebrate diversity\n\nRequisitos\n- Python\n",
    )
    assert [r.text for r in reqs] == ["Python"]


def test_pt_heading_variant_from_shared_lexicon() -> None:
    reqs = extract_requirements("Dev", "O que você precisa\n- Inglês avançado\n")
    assert [r.text for r in reqs] == ["Inglês avançado"]
