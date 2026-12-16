"""Cate fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.infrastructure.ingestion_fetchers_br import CateFetcher
from job_tracker_api.infrastructure.ingestion_http import FetchError
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_AJAX_URL,
    CATE_JOB_URL,
    CATE_LISTING_URL,
)

from .fetcher_fakes import FakeHttp


def _cate_card(job_id: str) -> str:
    return (
        f'<div class="card-vaga" data-id="{job_id}">'
        '<h4 class="empresa-vaga">E</h4><h5 class="titulo-vaga">T</h5>'
        '<div class="tags"><span>CLT</span></div>'
        '<div class="data-publicacao"><span>Publicada em: 01/11/2025</span></div>'
        "</div>"
    )


def _cate_detail_html() -> str:
    return (
        '<div class="desc-vaga-body">'
        '<div class="desc-vaga-header"><button>x</button></div>'
        '<div class="vaga-texto-holder"><h4>Sobre a vaga</h4>'
        "<p>Requisitos: Python e SQL</p></div>"
        '<div class="mt-4"><h4>Benefícios</h4><ul><li>Vale transporte</li></ul></div>'
        '<div class="alert-cursos">13 Cursos gratuitos</div>'
        "</div>"
    )


def test_cate_fetcher_follows_pagination() -> None:
    http = FakeHttp()
    page1 = '<a href="?action=get_vagas_filtro&pagina=2">2</a>' + _cate_card("1")
    page2 = _cate_card("2")
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro", page1)
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro&pagina=2", page2)

    jobs = CateFetcher(http).fetch()
    assert [j.external_id for j in jobs] == ["cate-1", "cate-2"]
    # The board's WAF rejects admin-ajax calls without a listing Referer.
    assert all(h == {"Referer": CATE_LISTING_URL} for h in http.get_headers)


def test_cate_fetcher_surfaces_http_errors() -> None:
    http = FakeHttp()
    with pytest.raises(FetchError, match="cate page 1 failed"):
        CateFetcher(http).fetch()


def test_cate_fetcher_enriches_descriptions_from_detail_endpoint() -> None:
    http = FakeHttp()
    page1 = '<a href="?action=get_vagas_filtro&pagina=2">2</a>' + _cate_card("1")
    page2 = _cate_card("2")
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro", page1)
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro&pagina=2", page2)
    detail = json.dumps({"status": "ok", "html": _cate_detail_html()})
    for job_id in ("1", "2"):
        http.queue_get(CATE_JOB_URL.format(job_id=job_id), detail)

    jobs = CateFetcher(http).fetch()
    assert len(jobs) == 2
    for job in jobs:
        assert "Requisitos: Python e SQL" in job.description
        assert "Vale transporte" in job.description
        # UI chrome from the detail modal must not leak into the description.
        assert "Cursos gratuitos" not in job.description


def test_cate_fetcher_detail_failure_keeps_listing_description() -> None:
    http = FakeHttp()
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro", _cate_card("1"))
    # Detail URL intentionally not queued -> FetchError -> degraded item.
    (job,) = CateFetcher(http).fetch()
    assert "CLT" in job.description
    assert "Requisitos" not in job.description
