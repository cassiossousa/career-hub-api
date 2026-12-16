"""Parser tests for the Cate SP vacancies listing HTML (no network)."""

from __future__ import annotations

from typing import TypedDict, Unpack

from job_tracker_api.domain.job_types import JobLevel, SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_JOB_URL,
    parse_cate_vaga_detail,
    parse_cate_vaga_detail_parts,
    parse_cate_vagas,
)


class CardOverrides(TypedDict, total=False):
    company: str
    title: str
    address: str
    tags: str
    published: str


def _card(job_id: str = "43153", **overrides: Unpack[CardOverrides]) -> str:
    company = overrides.get("company", "SO BATERIAS")
    title = overrides.get("title", "Ajudante de motorista")
    address = overrides.get("address", "Rua Hipócrates, Jardim da Saúde")
    tags = overrides.get(
        "tags", "<span>R$1.925,37 por Mês</span><span>Presencial</span><span>CLT</span>"
    )
    published = overrides.get("published", "Publicada em: 23/11/2026")
    return (
        f'<div class="card-vaga col-12" data-id="{job_id}">'
        '<div class="card-vaga-inner"><div class="descricao">'
        f'<h4 class="empresa-vaga mb-2">{company}</h4>'
        f'<h5 class="titulo-vaga">{title}</h5>'
        f'<p class="endereco-vaga">{address}</p>'
        "</div><div>"
        f'<div class="tags mt-2">{tags}</div>'
        f'<div class="data-publicacao mb-0"><span>{published}</span></div>'
        "</div></div></div>"
    )


def test_parse_cate_maps_fields() -> None:
    jobs = parse_cate_vagas(_card())
    assert len(jobs) == 1
    job = jobs[0]
    assert job.url == CATE_JOB_URL.format(job_id="43153")
    assert job.title == "Ajudante de motorista"
    assert job.company == "SO BATERIAS"
    assert job.location == "São Paulo, SP"
    assert job.external_id == "cate-43153"
    assert job.remote is False
    assert job.salary_min == 1925
    assert job.salary_max == 1925
    assert job.salary_period == SalaryPeriod.MONTHLY
    assert job.posted_at is not None
    assert job.posted_at.year == 2026
    assert job.posted_at.month == 11
    assert "Rua Hipócrates" in job.description
    assert "CLT" in job.description


def test_parse_cate_remote_modality() -> None:
    jobs = parse_cate_vagas(_card(tags="<span>Remoto</span><span>CLT</span>"))
    assert jobs[0].remote is True


def test_parse_cate_skips_incomplete_cards() -> None:
    html = (
        '<div class="card-vaga" data-id="1"><h4 class="empresa-vaga">E</h4></div>'
        '<div class="card-vaga" data-id="2"><h5 class="titulo-vaga">T</h5></div>'
        '<div class="card-vaga"><h4 class="empresa-vaga">E</h4><h5 class="titulo-vaga">T</h5></div>'
    )
    assert parse_cate_vagas(html) == ()


def test_parse_cate_salary_and_level_edges() -> None:
    jobs = parse_cate_vagas(
        _card(
            title="Estagiário de TI",
            tags="<span>Não informado</span><span>Híbrido</span>",
            published="",
        )
    )
    job = jobs[0]
    assert job.level is JobLevel.INTERN
    assert job.salary_min is None
    assert job.salary_period is None
    assert job.posted_at is None
    assert job.remote is False  # híbrido is not remote-only


def test_parse_cate_multiple_cards() -> None:
    html = _card("1") + _card("2", company="Other", title="Vendedor")
    jobs = parse_cate_vagas(html)
    assert [j.external_id for j in jobs] == ["cate-1", "cate-2"]


def test_parse_cate_empty_and_deterministic() -> None:
    assert parse_cate_vagas("") == ()
    html = _card()
    assert parse_cate_vagas(html) == parse_cate_vagas(html)


def test_parse_cate_vaga_detail_extracts_body_and_drops_chrome() -> None:
    html = (
        '<div class="desc-vaga-body">'
        '<div class="desc-vaga-header"><button class="fechar">x</button></div>'
        '<div class="vaga-texto-holder"><h4>Sobre a vaga</h4>'
        "<p>Auxiliar de serviços gerais</p></div>"
        '<div class="mt-4"><h4>O que a empresa pede</h4>'
        "<ul><li>Fundamental completo</li></ul></div>"
        '<div class="alert-cursos">13 Cursos gratuitos</div>'
        "</div>"
    )
    text = parse_cate_vaga_detail(html)
    assert text is not None
    assert "Auxiliar de serviços gerais" in text
    assert "Fundamental completo" in text
    assert "Cursos gratuitos" not in text


def test_parse_cate_vaga_detail_returns_none_without_body() -> None:
    assert parse_cate_vaga_detail("<div>no body</div>") is None
    assert parse_cate_vaga_detail("") is None


def test_parse_cate_vaga_detail_parts_extracts_emphasis() -> None:
    html = (
        '<div class="desc-vaga-body">'
        "<p>Procuramos <strong>Python</strong> e <b>SQL</b></p>"
        '<div class="alert-cursos"><strong>Curso grátis</strong></div>'
        "</div>"
    )
    text, emphasized = parse_cate_vaga_detail_parts(html)
    assert text is not None
    assert "Python" in text
    # Chrome inside .alert-cursos is decomposed before emphasis extraction.
    assert emphasized == ("Python", "SQL")
    assert parse_cate_vaga_detail_parts("<div>no body</div>") == (None, ())
