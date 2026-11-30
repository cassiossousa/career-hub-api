"""Sólides fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping

import httpx

from job_tracker_api.infrastructure.ingestion_fetchers_solides import SolidesFetcher

from .fetcher_fakes import (
    FakeHttp,
    PostHandler,
)


def _solides_handler(
    search_payload: str,
    profile_payload: str | None = None,
    profile_error: bool = False,
) -> PostHandler:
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
            params = body.get("params") if isinstance(body, dict) else {}
            name = params.get("name") if isinstance(params, dict) else None
            if name == "buscar_vagas_por_perfil":
                if profile_error:
                    return httpx.Response(
                        200,
                        json={
                            "jsonrpc": "2.0",
                            "id": 1,
                            "error": {"code": -1, "message": "boom"},
                        },
                    )
                text = profile_payload or search_payload
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {"content": [{"type": "text", "text": text}]},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"content": [{"type": "text", "text": search_payload}]},
                },
            )
        raise AssertionError(f"unexpected method {method}")

    return handler


def _solides_vaga(job_id: int, title: str, **extra: object) -> dict[str, object]:
    return {
        "id": job_id,
        "titulo": title,
        "empresa": "Acme",
        "local": "SP",
        "modalidade": "Remoto",
        "link_candidatura": f"https://vagas.solides.com.br/vaga/{job_id}",
        **extra,
    }


def test_solides_fetcher_dedups_across_queries() -> None:
    http = FakeHttp()
    vaga = _solides_vaga(1, "Dev")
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


def test_solides_fetcher_fetches_full_description_for_truncated_vagas() -> None:
    http = FakeHttp()
    short_desc = "x" * 100
    full_desc = "y" * 2500
    vagas = [
        _solides_vaga(10, "Dev", descricao=short_desc),
        _solides_vaga(11, "Ops", descricao=full_desc),
    ]
    search_payload = json.dumps({"vagas": vagas, "total_paginas": 1})
    detail_payload = json.dumps({"id": 10, "descricao": full_desc})
    calls: list[str] = []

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
            params = body.get("params") if isinstance(body, dict) else {}
            name = params.get("name") if isinstance(params, dict) else None
            calls.append(str(name))
            text = detail_payload if name == "detalhar_vaga" else search_payload
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"content": [{"type": "text", "text": text}]},
                },
            )
        raise AssertionError(f"unexpected method {method}")

    http.set_post_handler(handler)
    jobs = SolidesFetcher(http).fetch()
    assert calls.count("detalhar_vaga") == 1
    by_id = {j.external_id: j for j in jobs}
    assert len(by_id["solides-10"].description) >= len(full_desc)
    assert by_id["solides-11"].description == full_desc


def test_solides_fetcher_profile_query_leads_results() -> None:
    http = FakeHttp()
    profile_payload = json.dumps({"vagas": [_solides_vaga(50, "Match")], "total_paginas": 1})
    search_payload = json.dumps({"vagas": [_solides_vaga(51, "Std")], "total_paginas": 1})
    http.set_post_handler(_solides_handler(search_payload, profile_payload))
    jobs = SolidesFetcher(
        http,
        profile_context="backend python dev",
        search_queries=("backend python",),
    ).fetch()
    # Profile hit leads; the standard-query hit follows (deduped across
    # the two standard queries).
    assert [j.external_id for j in jobs] == ["solides-50", "solides-51"]
    names = [
        (p[1].get("params") or {}).get("name")
        for p in http.posts
        if isinstance(p[1], dict) and p[1].get("method") == "tools/call"
    ]
    assert names[0] == "buscar_vagas_por_perfil"


def test_solides_fetcher_profile_failure_degrades_to_standard() -> None:
    http = FakeHttp()
    search_payload = json.dumps({"vagas": [_solides_vaga(60, "Std")], "total_paginas": 1})
    http.set_post_handler(_solides_handler(search_payload, profile_error=True))
    jobs = SolidesFetcher(
        http,
        profile_context="ctx",
        search_queries=("q",),
    ).fetch()
    assert [j.external_id for j in jobs] == ["solides-60"]
