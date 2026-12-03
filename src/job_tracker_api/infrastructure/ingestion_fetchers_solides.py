"""Sólides fetcher — official public MCP server (candidate ATS).

Split from ``ingestion_fetchers_br`` to keep modules under the length
cap; the other Brazilian-source fetchers stay there.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_mcp import (
    McpError,
    McpSession,
)
from job_tracker_api.infrastructure.ingestion_parsers import dedupe_jobs
from job_tracker_api.infrastructure.ingestion_parsers_solides import (
    parse_solides_vagas,
)

SOLIDES_MCP_URL = "https://mcp.solides.com.br/ats/candidate"
SOLIDES_PAGE_SIZE = 50
# Bounds per run: remote nationwide + São Paulo capital (non-remote).
SOLIDES_MAX_PAGES_PER_QUERY = 10
SOLIDES_MAX_DETAIL_FETCHES = 100
# Listing ``descricao`` is truncated around ~600 chars; shorter means the
# detail tool is worth a call (full text observed ~2100 chars).
SOLIDES_DETAIL_MIN_CHARS = 1000
# Bounds for the opt-in profile-driven query: one extra MCP call per run.
SOLIDES_PROFILE_PAGE_LIMIT = SOLIDES_PAGE_SIZE

_SOLIDES_QUERIES: tuple[dict[str, object], ...] = (
    {"jobsType": ["remoto"]},
    {"locations": ["São Paulo - SP"], "jobsType": ["presencial", "hibrido"]},
)


class SolidesFetcher:
    """Sólides vagas via the official public MCP search tools.

    ``profile_context`` + ``search_queries`` enable the match-aware
    ``buscar_vagas_por_perfil`` tool (config-gated): its results lead the
    item order so they reach enrichment budgets first. Sólides delegates
    scoring to the caller, so this is ordering only — never a persisted
    score (ADR 0015).
    """

    source = JobSource.SOLIDES
    # Page-capped queries over filtered subsets — absence proves nothing.
    full_enumeration = False

    def __init__(
        self,
        http: PoliteHttpClient,
        *,
        profile_context: str = "",
        search_queries: tuple[str, ...] = (),
    ) -> None:
        self._http = http
        self._profile_context = profile_context.strip()
        self._search_queries = tuple(q.strip() for q in search_queries if q.strip())

    def fetch(self) -> tuple[IngestedJob, ...]:
        session = McpSession(self._http, SOLIDES_MCP_URL)
        try:
            session.initialize()
        except McpError as exc:
            raise FetchError(f"solides MCP init failed: {exc}") from exc
        return tuple(self._collect(session))

    def _collect(self, session: McpSession) -> list[IngestedJob]:
        items: list[IngestedJob] = []
        seen: set[str] = set()
        detail_budget = [SOLIDES_MAX_DETAIL_FETCHES]
        detail_done: set[object] = set()
        # Match-aware profile query first: its hits are the prioritization
        # signal for downstream enrichment budgets.
        if self._profile_context and self._search_queries:
            dedupe_jobs(items, seen, self._profile_search(session, detail_budget, detail_done))
        for query in _SOLIDES_QUERIES:
            dedupe_jobs(items, seen, self._search(session, query, detail_budget, detail_done))
        return items

    def _profile_search(
        self,
        session: McpSession,
        detail_budget: list[int],
        detail_done: set[object],
    ) -> list[IngestedJob]:
        """One ``buscar_vagas_por_perfil`` call; failures degrade to []."""
        try:
            payload = session.call_tool(
                "buscar_vagas_por_perfil",
                {
                    "profileContext": self._profile_context,
                    "searchQueries": list(self._search_queries),
                    "limit": SOLIDES_PROFILE_PAGE_LIMIT,
                },
            )
            self._enrich_vagas(session, payload, detail_budget, detail_done)
            return list(parse_solides_vagas(payload))
        except (McpError, ValueError):
            return []

    def _call_page(
        self,
        session: McpSession,
        arguments: dict[str, object],
        detail_budget: list[int],
        detail_done: set[object],
    ) -> tuple[object, tuple[IngestedJob, ...]]:
        try:
            payload = session.call_tool("buscar_vagas", arguments)
        except McpError as exc:
            raise FetchError(f"solides MCP call failed: {exc}") from exc
        try:
            self._enrich_vagas(session, payload, detail_budget, detail_done)
            return payload, parse_solides_vagas(payload)
        except ValueError as exc:
            raise FetchError(f"solides parse failed: {exc}") from exc

    def _search(
        self,
        session: McpSession,
        query: dict[str, object],
        detail_budget: list[int],
        detail_done: set[object],
    ) -> list[IngestedJob]:
        jobs: list[IngestedJob] = []
        for page in range(1, SOLIDES_MAX_PAGES_PER_QUERY + 1):
            arguments = {**query, "page": page, "take": SOLIDES_PAGE_SIZE}
            payload, page_jobs = self._call_page(session, arguments, detail_budget, detail_done)
            jobs.extend(page_jobs)
            total_pages = _solides_total_pages(payload)
            if not page_jobs or (total_pages is not None and page >= total_pages):
                break
        return jobs

    @staticmethod
    def _enrich_vagas(
        session: McpSession,
        payload: object,
        detail_budget: list[int],
        detail_done: set[object],
    ) -> None:
        """Replace truncated listing ``descricao`` via ``detalhar_vaga``.

        The search tool truncates descriptions (~600 chars observed); the
        detail tool returns the full text. Mutates the raw ``vagas`` dicts
        in place before parsing. Detail failures degrade silently — the
        truncated description is still usable.
        """
        if not isinstance(payload, dict) or detail_budget[0] <= 0:
            return
        vagas = payload.get("vagas")
        if not isinstance(vagas, list):
            return
        for vaga in vagas:
            if detail_budget[0] <= 0:
                return
            _enrich_vaga(session, vaga, detail_budget, detail_done)


def _detail_candidate(vaga: object) -> dict[str, object] | None:
    if not isinstance(vaga, dict):
        return None
    descricao = vaga.get("descricao")
    if not isinstance(descricao, str) or len(descricao) >= SOLIDES_DETAIL_MIN_CHARS:
        return None
    return vaga


def _fresh_vaga_id(vaga: dict[str, object], detail_done: set[object]) -> object | None:
    vaga_id = vaga.get("id")
    if vaga_id is None or vaga_id in detail_done:
        return None
    return vaga_id


def _apply_detail(vaga: dict[str, object], detail: object) -> None:
    if isinstance(detail, dict) and isinstance(detail.get("descricao"), str):
        vaga["descricao"] = detail["descricao"]


def _enrich_vaga(
    session: McpSession,
    vaga: object,
    detail_budget: list[int],
    detail_done: set[object],
) -> None:
    vaga_dict = _detail_candidate(vaga)
    if vaga_dict is None:
        return
    vaga_id = _fresh_vaga_id(vaga_dict, detail_done)
    if vaga_id is None:
        return
    detail_done.add(vaga_id)
    detail_budget[0] -= 1
    try:
        detail = session.call_tool("detalhar_vaga", {"id": vaga_id})
    except McpError:
        return
    _apply_detail(vaga_dict, detail)


def _solides_total_pages(payload: object) -> int | None:
    if not isinstance(payload, dict):
        return None
    value = payload.get("total_paginas")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None
