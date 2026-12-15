"""Parser tests for Sólides MCP ``buscar_vagas`` payloads (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_solides import parse_solides_vagas


def _vaga(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": 987,
        "titulo": "Engenheiro de Software",
        "empresa": "Solides Corp",
        "local": "São Paulo, SP",
        "modalidade": "Remoto",
        "senioridade": "Pleno",
        "contrato": "CLT",
        "salario": "R$ 7.000",
        "publicado_em": "2025-11-20",
        "link_candidatura": "https://vagas.solides.com.br/vaga/987",
        "descricao": "<p>Descrição <b>da vaga</b></p>",
    }
    base.update(overrides)
    return base


def test_parse_solides_maps_fields() -> None:
    jobs = parse_solides_vagas({"vagas": [_vaga()]})
    assert len(jobs) == 1
    job = jobs[0]
    assert job.url == "https://vagas.solides.com.br/vaga/987"
    assert job.title == "Engenheiro de Software"
    assert job.company == "Solides Corp"
    assert job.location == "São Paulo, SP"
    assert job.external_id == "solides-987"
    assert job.remote is True
    assert job.level is JobLevel.MID
    assert job.salary_min == 7000
    assert job.salary_max == 7000
    assert job.salary_period == SalaryPeriod.MONTHLY
    assert job.posted_at is not None
    assert job.posted_at.year == 2025
    assert "da vaga" in job.description


def test_parse_solides_bold_terms_become_emphasized() -> None:
    jobs = parse_solides_vagas({"vagas": [_vaga()]})
    assert jobs[0].emphasized == ("da vaga",)


def test_parse_solides_rejects_malformed_payloads() -> None:
    with pytest.raises(ValueError, match="not an object"):
        parse_solides_vagas("nope")
    with pytest.raises(ValueError, match="vagas"):
        parse_solides_vagas({"total": 0})


def test_parse_solides_skips_items_missing_required_fields() -> None:
    jobs = parse_solides_vagas(
        {
            "vagas": [
                _vaga(id=None),
                _vaga(titulo=""),
                _vaga(empresa=""),
                _vaga(link_candidatura=""),
                "not-a-dict",
            ]
        }
    )
    assert jobs == ()


def test_parse_solides_salary_ranges_and_labels() -> None:
    cases = (
        ("R$ 5.000 a R$ 8.000", (5000, 8000)),
        ("R$ 1.234.567,89", (1234567, 1234567)),
        ("Não informado", (None, None)),
        ("", (None, None)),
        ("A combinar", (None, None)),
    )
    for label, expected in cases:
        jobs = parse_solides_vagas({"vagas": [_vaga(salario=label)]})
        assert (jobs[0].salary_min, jobs[0].salary_max) == expected, label


def test_parse_solides_salary_decimal_and_ceiling() -> None:
    """Regression: 'Até R$ 6878.65' must not concatenate cents into 687865."""
    cases = (
        # MCP emits US-style dot decimals; integer part wins, cents dropped.
        ("Até R$ 6878.65", (None, 6878)),
        ("R$ 6878.65", (6878, 6878)),
        ("A partir de R$ 5.000", (5000, None)),
        ("R$ 6.878,65", (6878, 6878)),
    )
    for label, expected in cases:
        jobs = parse_solides_vagas({"vagas": [_vaga(salario=label)]})
        assert (jobs[0].salary_min, jobs[0].salary_max) == expected, label


def test_parse_solides_salary_period_from_label() -> None:
    annual = parse_solides_vagas({"vagas": [_vaga(salario="R$ 7.000 por ano")]})
    assert annual[0].salary_period == SalaryPeriod.ANNUAL
    plain = parse_solides_vagas({"vagas": [_vaga(salario="R$ 7.000")]})
    assert plain[0].salary_period == SalaryPeriod.MONTHLY
    missing = parse_solides_vagas({"vagas": [_vaga(salario="Não informado")]})
    assert missing[0].salary_period is None


def test_parse_solides_level_and_modality() -> None:
    jobs = parse_solides_vagas(
        {
            "vagas": [
                _vaga(senioridade="Estágio", modalidade="Presencial"),
                _vaga(senioridade="Senior", modalidade="Híbrido"),
            ]
        }
    )
    assert jobs[0].level is JobLevel.INTERN
    assert jobs[0].remote is False
    assert jobs[1].level is JobLevel.SENIOR
    assert jobs[1].remote is False


def test_parse_solides_tags_slugify_habilidades_and_areas() -> None:
    jobs = parse_solides_vagas(
        {
            "vagas": [
                _vaga(
                    habilidades="Python, Django REST Framework, Análise de dados, .NET",
                    areas="Tecnologia",
                )
            ]
        }
    )
    assert jobs[0].tags == (
        "analise-de-dados",
        "django-rest-framework",
        "net",
        "python",
        "tecnologia",
    )


def test_parse_solides_tags_truncate_long_labels() -> None:
    label = "Inteligência Artificial Generativa aplicada ao desenvolvimento"
    jobs = parse_solides_vagas({"vagas": [_vaga(habilidades=label)]})
    (tag,) = jobs[0].tags
    assert 0 < len(tag) <= 40
    assert not tag.startswith("-")
    assert not tag.endswith("-")


def test_parse_solides_tags_dedupe_and_cap() -> None:
    many = ", ".join(f"Skill {i}" for i in range(30))
    jobs = parse_solides_vagas({"vagas": [_vaga(habilidades=f"Python, python, {many}")]})
    tags = jobs[0].tags
    assert len(tags) == 20
    assert len(set(tags)) == len(tags)


def test_parse_solides_deterministic() -> None:
    payload = {"vagas": [_vaga()]}
    assert parse_solides_vagas(payload) == parse_solides_vagas(payload)


def test_parse_solides_home_office_and_contract_type() -> None:
    jobs = parse_solides_vagas(
        {
            "vagas": [
                _vaga(modalidade="Presencial", home_office="Sim", contrato="PJ"),
            ]
        }
    )
    job = jobs[0]
    assert job.remote is True
    assert job.contract_type == "PJ"
    assert job.currency == "BRL"


def test_parse_solides_pcd_flag_becomes_tag() -> None:
    jobs = parse_solides_vagas({"vagas": [_vaga(pcd=True)]})
    assert "pcd" in jobs[0].tags
