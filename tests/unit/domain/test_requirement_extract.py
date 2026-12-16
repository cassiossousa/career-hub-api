"""Tests for deterministic requirement-section extraction."""

from __future__ import annotations

from job_tracker_api.domain.job_documents import RequirementClassification
from job_tracker_api.domain.requirement_emphasis import extract_requirements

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
