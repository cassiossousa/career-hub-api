"""Fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping

import httpx
import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers import (
    RemoteBoardsFetcher,
    build_fetchers,
)
from job_tracker_api.infrastructure.ingestion_fetchers_br import (
    CateFetcher,
    EmpregosComBrFetcher,
    GupyFetcher,
    SolidesFetcher,
)
from job_tracker_api.infrastructure.ingestion_fetchers_google import (
    GoogleJobsFetcher,
)
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_AJAX_URL,
    CATE_LISTING_URL,
)
from job_tracker_api.infrastructure.ingestion_parsers_empregos import EMPREGOS_SEARCH_URL

PostHandler = Callable[[str, object, Mapping[str, str] | None], httpx.Response]


class _FakeHttp(PoliteHttpClient):
    """PoliteHttpClient stand-in serving canned responses; no sockets."""

    def __init__(self) -> None:
        self.get_calls: list[str] = []
        self.get_headers: list[Mapping[str, str] | None] = []
        self.posts: list[tuple[str, object]] = []
        self._get_responses: dict[str, str] = {}
        self._post_handler: PostHandler = lambda url, payload, headers: httpx.Response(500)

    def queue_get(self, url: str, text: str) -> None:
        self._get_responses[url] = text

    def set_post_handler(self, handler: PostHandler) -> None:
        self._post_handler = handler

    def get_text(self, url: str, *, headers: Mapping[str, str] | None = None) -> str:
        self.get_calls.append(url)
        self.get_headers.append(headers)
        if url not in self._get_responses:
            raise FetchError(f"unexpected GET {url}")
        return self._get_responses[url]

    def get_json(self, url: str) -> object:
        return json.loads(self.get_text(url))

    def post(
        self,
        url: str,
        payload: object,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        self.posts.append((url, payload))
        return self._post_handler(url, payload, headers)


def _empregos_item(reference_id: int) -> dict[str, object]:
    return {
        "referenceId": reference_id,
        "title": f"Dev {reference_id}",
        "company": {"name": "Acme"},
        "location": [{"city": "SP", "stateAbbreviation": "SP"}],
        "workplaceTypes": "Remoto",
        "createdAt": "2025-11-20T10:00:00Z",
    }


def test_empregos_fetcher_paginates_until_short_page() -> None:
    http = _FakeHttp()
    full_page = {"jobPostingCollection": [_empregos_item(i) for i in range(200)]}
    short_page = {"jobPostingCollection": [_empregos_item(999)]}
    pages = iter([json.dumps(full_page), json.dumps(short_page)])

    def handler(url: str, payload: object, headers: Mapping[str, str] | None) -> httpx.Response:
        assert url == EMPREGOS_SEARCH_URL
        body = payload if isinstance(payload, dict) else {}
        assert body["page"] in (1, 2)
        return httpx.Response(200, text=next(pages))

    http.set_post_handler(handler)
    jobs = EmpregosComBrFetcher(http).fetch()
    assert len(jobs) == 201
    assert jobs[-1].external_id == "empregos-999"
    assert len(http.posts) == 2


def _cate_card(job_id: str) -> str:
    return (
        f'<div class="card-vaga" data-id="{job_id}">'
        '<h4 class="empresa-vaga">E</h4><h5 class="titulo-vaga">T</h5>'
        '<div class="tags"><span>CLT</span></div>'
        '<div class="data-publicacao"><span>Publicada em: 01/11/2025</span></div>'
        "</div>"
    )


def test_cate_fetcher_follows_pagination() -> None:
    http = _FakeHttp()
    page1 = '<a href="?action=get_vagas_filtro&pagina=2">2</a>' + _cate_card("1")
    page2 = _cate_card("2")
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro", page1)
    http.queue_get(CATE_AJAX_URL + "?action=get_vagas_filtro&pagina=2", page2)

    jobs = CateFetcher(http).fetch()
    assert [j.external_id for j in jobs] == ["cate-1", "cate-2"]
    # The board's WAF rejects admin-ajax calls without a listing Referer.
    assert all(h == {"Referer": CATE_LISTING_URL} for h in http.get_headers)


def test_cate_fetcher_surfaces_http_errors() -> None:
    http = _FakeHttp()
    with pytest.raises(FetchError, match="cate page 1 failed"):
        CateFetcher(http).fetch()


def test_solides_fetcher_dedups_across_queries() -> None:
    http = _FakeHttp()
    vaga = {
        "id": 1,
        "titulo": "Dev",
        "empresa": "Acme",
        "local": "SP",
        "modalidade": "Remoto",
        "link_candidatura": "https://vagas.solides.com.br/vaga/1",
    }
    payload = json.dumps({"vagas": [vaga], "total_paginas": 1})

    def handler(url: str, body: object, headers: Mapping[str, str] | None) -> httpx.Response:
        method = body.get("method") if isinstance(body, dict) else None
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"mcp-session-id": "sess-1"},
                json={"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "x"}},
            )
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/call":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"content": [{"type": "text", "text": payload}]},
                },
            )
        raise AssertionError(f"unexpected method {method}")

    http.set_post_handler(handler)
    jobs = SolidesFetcher(http).fetch()
    # The same vaga matches both the remoto and SP queries — deduped once.
    assert len(jobs) == 1
    assert jobs[0].external_id == "solides-1"
    # initialize + initialized + one tools/call per query (2 queries).
    methods = [p[1].get("method") if isinstance(p[1], dict) else None for p in http.posts]
    assert methods.count("tools/call") == 2


def test_build_fetchers_live_mode_registers_real_fetchers() -> None:
    fetchers = build_fetchers(_FakeHttp())
    assert isinstance(fetchers[JobSource.REMOTE], RemoteBoardsFetcher)
    assert isinstance(fetchers[JobSource.SOLIDES], SolidesFetcher)
    assert isinstance(fetchers[JobSource.GUPY], GupyFetcher)
    assert isinstance(fetchers[JobSource.GOOGLE_JOBS], GoogleJobsFetcher)
    assert fetchers[JobSource.MANUAL].fetch() == ()


def test_build_fetchers_disabled_marks_live_sources_unsupported() -> None:
    fetchers = build_fetchers(_FakeHttp(), live=False)
    for source in (
        JobSource.REMOTE,
        JobSource.SOLIDES,
        JobSource.EMPREGOS_COM_BR,
        JobSource.CASA_DO_TRABALHADOR,
        JobSource.GUPY,
        JobSource.GOOGLE_JOBS,
    ):
        with pytest.raises(IngestionUnsupportedError, match="live fetching disabled"):
            fetchers[source].fetch()
    # Non-feed sources keep their honest behavior: manual stays empty.
    assert fetchers[JobSource.MANUAL].fetch() == ()
