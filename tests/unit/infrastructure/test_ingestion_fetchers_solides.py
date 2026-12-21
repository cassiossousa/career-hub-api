"""Sólides fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping

import httpx

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers import (
    FetcherTuning,
    build_fetchers,
)
from job_tracker_api.infrastructure.ingestion_fetchers_solides import (
    SOLIDES_PROFILE_PAGE_LIMIT,
    SolidesFetcher,
)

from .fetcher_fakes import (
    FakeHttp,
    PostHandler,
)


def _session_ok() -> httpx.Response:
    return httpx.Response(
        200,
        headers={"mcp-session-id": "sess-1"},
        json={"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "x"}},
    )


def _rpc_result(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"content": [{"type": "text", "text": text}]},
        },
    )


def _rpc_error(message: str) -> httpx.Response:
    return httpx.Response(
        200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -1, "message": message}}
    )


def _rpc_method(body: object) -> object:
    return body.get("method") if isinstance(body, dict) else None


def _tool_name(body: object) -> str | None:
    if not isinstance(body, dict):
        return None
    params = body.get("params")
    if not isinstance(params, dict):
        return None
    name = params.get("name")
    return name if isinstance(name, str) else None


def _mcp_handler(on_tool_call: Callable[[str | None], httpx.Response]) -> PostHandler:
    """MCP session preamble; ``tools/call`` dispatches to ``on_tool_call``."""

    def handler(url: str, body: object, headers: Mapping[str, str] | None) -> httpx.Response:
        method = _rpc_method(body)
        if method == "initialize":
            return _session_ok()
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/call":
            return on_tool_call(_tool_name(body))
        raise AssertionError(f"unexpected method {method}")

    return handler


def _profile_response(
    profile_payload: str | None, search_payload: str, profile_error: bool
) -> httpx.Response:
    if profile_error:
        return _rpc_error("boom")
    return _rpc_result(profile_payload or search_payload)


def _solides_handler(
    search_payload: str,
    profile_payload: str | None = None,
    profile_error: bool = False,
) -> PostHandler:
    def on_tool_call(name: str | None) -> httpx.Response:
        if name == "buscar_vagas_por_perfil":
            return _profile_response(profile_payload, search_payload, profile_error)
        return _rpc_result(search_payload)

    return _mcp_handler(on_tool_call)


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

    http.set_post_handler(_mcp_handler(lambda _name: _rpc_result(payload)))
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

    def on_tool_call(name: str | None) -> httpx.Response:
        calls.append(str(name))
        text = detail_payload if name == "detalhar_vaga" else search_payload
        return _rpc_result(text)

    http.set_post_handler(_mcp_handler(on_tool_call))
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


def _tool_call_arguments(http: FakeHttp, tool: str) -> list[object]:
    """``arguments`` payloads of every ``tools/call`` for ``tool``."""
    found: list[object] = []
    for _url, body in http.posts:
        if not isinstance(body, dict) or body.get("method") != "tools/call":
            continue
        params = body.get("params")
        if isinstance(params, dict) and params.get("name") == tool:
            found.append(params.get("arguments"))
    return found


def test_build_fetchers_wires_solides_tuning() -> None:
    """``build_fetchers`` must pass profile_context/search_queries through."""
    http = FakeHttp()
    empty = json.dumps({"vagas": [], "total_paginas": 0})
    http.set_post_handler(_mcp_handler(lambda _name: _rpc_result(empty)))
    tuning = FetcherTuning(
        solides_profile_context="backend python dev",
        solides_search_queries=("backend python",),
    )
    fetchers = build_fetchers(http, tuning=tuning)
    assert fetchers[JobSource.SOLIDES].fetch() == ()
    assert _tool_call_arguments(http, "buscar_vagas_por_perfil") == [
        {
            "profileContext": "backend python dev",
            "searchQueries": ["backend python"],
            "limit": SOLIDES_PROFILE_PAGE_LIMIT,
        }
    ]
