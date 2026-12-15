"""Brazilian-source fetcher orchestration tests (no network)."""

from __future__ import annotations

import json

from job_tracker_api.infrastructure.ingestion_fetchers_br import CateFetcher
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_AJAX_URL,
    CATE_JOB_URL,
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


def test_cate_fetcher_detail_merge_carries_emphasis_terms() -> None:
    http = FakeHttp()
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro", _cate_card("1"))
    detail = json.dumps(
        {
            "status": "ok",
            "html": (
                '<div class="desc-vaga-body">'
                "<p>Buscamos <strong>Kubernetes</strong> em produção</p>"
                "</div>"
            ),
        }
    )
    http.queue_get(CATE_JOB_URL.format(job_id="1"), detail)

    (job,) = CateFetcher(http).fetch()
    assert job.emphasized == ("Kubernetes",)
    assert "Kubernetes" in job.description
