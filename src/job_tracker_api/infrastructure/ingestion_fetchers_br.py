"""Brazilian-source fetchers: Sólides MCP, Empregos.com.br, Cate SP, Gupy.

Split from ``ingestion_fetchers`` to keep modules under the length cap;
the remote-board fetcher, unsupported/empty fetchers, and the
``build_fetchers`` registry stay there. See
``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

import json
import re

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
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_AJAX_URL,
    CATE_LISTING_URL,
    parse_cate_vagas,
)
from job_tracker_api.infrastructure.ingestion_parsers_empregos import (
    EMPREGOS_MAX_PAGES,
    EMPREGOS_PAGE_SIZE,
    EMPREGOS_SEARCH_URL,
    parse_empregos_search,
)
from job_tracker_api.infrastructure.ingestion_parsers_gupy import (
    GUPY_MAX_PAGES,
    GUPY_PAGE_SIZE,
    GUPY_SEARCH_URL,
    parse_gupy_jobs,
)
from job_tracker_api.infrastructure.ingestion_parsers_solides import (
    parse_solides_vagas,
)

SOLIDES_MCP_URL = "https://mcp.solides.com.br/ats/candidate"
SOLIDES_PAGE_SIZE = 50
# Bounds per run: remote nationwide + São Paulo capital (non-remote).
SOLIDES_MAX_PAGES_PER_QUERY = 10
CATE_MAX_PAGES = 60


class SolidesFetcher:
    """Sólides vagas via the official public MCP search tools."""

    source = JobSource.SOLIDES
    # Page-capped queries over filtered subsets — absence proves nothing.
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        session = McpSession(self._http, SOLIDES_MCP_URL)
        try:
            session.initialize()
        except McpError as exc:
            raise FetchError(f"solides MCP init failed: {exc}") from exc
        items: list[IngestedJob] = []
        seen: set[str] = set()
        queries: tuple[dict[str, object], ...] = (
            {"jobsType": ["remoto"]},
            {"locations": ["São Paulo - SP"], "jobsType": ["presencial", "hibrido"]},
        )
        for query in queries:
            for item in self._search(session, query):
                key = item.external_id or item.url
                if key not in seen:
                    seen.add(key)
                    items.append(item)
        return tuple(items)

    def _search(self, session: McpSession, query: dict[str, object]) -> list[IngestedJob]:
        jobs: list[IngestedJob] = []
        for page in range(1, SOLIDES_MAX_PAGES_PER_QUERY + 1):
            arguments = {**query, "page": page, "take": SOLIDES_PAGE_SIZE}
            try:
                payload = session.call_tool("buscar_vagas", arguments)
            except McpError as exc:
                raise FetchError(f"solides MCP call failed: {exc}") from exc
            try:
                page_jobs = parse_solides_vagas(payload)
            except ValueError as exc:
                raise FetchError(f"solides parse failed: {exc}") from exc
            jobs.extend(page_jobs)
            total_pages = _solides_total_pages(payload)
            if not page_jobs or (total_pages is not None and page >= total_pages):
                break
        return jobs


def _solides_total_pages(payload: object) -> int | None:
    if not isinstance(payload, dict):
        return None
    value = payload.get("total_paginas")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


class EmpregosComBrFetcher:
    """Empregos.com.br public elasticsearch-backed search API."""

    source = JobSource.EMPREGOS_COM_BR
    # Page-capped window over ~100k postings — absence proves nothing.
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        jobs: list[IngestedJob] = []
        for page in range(1, EMPREGOS_MAX_PAGES + 1):
            body = {
                "keyword": "",
                "filters": [],
                "page": page,
                "size": EMPREGOS_PAGE_SIZE,
                "order": 0,
                "distance": None,
            }
            try:
                response = self._http.post(EMPREGOS_SEARCH_URL, body)
                payload = json.loads(response.text)
            except (FetchError, ValueError) as exc:
                raise FetchError(f"empregos page {page} failed: {exc}") from exc
            try:
                page_jobs = parse_empregos_search(payload)
            except ValueError as exc:
                raise FetchError(f"empregos parse failed: {exc}") from exc
            jobs.extend(page_jobs)
            if len(page_jobs) < EMPREGOS_PAGE_SIZE:
                break
        return tuple(jobs)


class CateFetcher:
    """Cate — Prefeitura de São Paulo job board (Casa do Trabalhador SP)."""

    source = JobSource.CASA_DO_TRABALHADOR
    # Fetches every listing page; a mid-run failure aborts the whole run.
    full_enumeration = True

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        jobs: list[IngestedJob] = []
        last_page = 1
        for page in range(1, CATE_MAX_PAGES + 1):
            url = f"{CATE_AJAX_URL}?action=get_vagas_filtro"
            if page > 1:
                url = f"{url}&pagina={page}"
            try:
                # The board's WAF 403s admin-ajax calls without a Referer
                # from the listing page.
                html = self._http.get_text(url, headers={"Referer": CATE_LISTING_URL})
            except FetchError as exc:
                raise FetchError(f"cate page {page} failed: {exc}") from exc
            try:
                page_jobs = parse_cate_vagas(html)
            except Exception as exc:
                raise FetchError(f"cate parse failed on page {page}: {exc}") from exc
            jobs.extend(page_jobs)
            last_page = max(last_page, _cate_last_page(html))
            if page >= last_page or not page_jobs:
                break
        return tuple(jobs)


class GupyFetcher:
    """Gupy public job portal — aggregates every Gupy-hosted employer."""

    source = JobSource.GUPY
    # Page-capped window over ~80k postings, newest-first.
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for page in range(GUPY_MAX_PAGES):
            offset = page * GUPY_PAGE_SIZE
            url = f"{GUPY_SEARCH_URL}?limit={GUPY_PAGE_SIZE}&offset={offset}"
            try:
                payload = self._http.get_json(url)
            except FetchError as exc:
                raise FetchError(f"gupy page {page + 1} failed: {exc}") from exc
            try:
                page_jobs = parse_gupy_jobs(payload)
            except ValueError as exc:
                raise FetchError(f"gupy parse failed: {exc}") from exc
            for item in page_jobs:
                key = item.external_id or item.url
                if key not in seen:
                    seen.add(key)
                    items.append(item)
            if len(page_jobs) < GUPY_PAGE_SIZE:
                break
        return tuple(items)


def _cate_last_page(html: str) -> int:
    pages = [int(p) for p in re.findall(r"[?&]pagina=(\d+)", html)]
    return max(pages) if pages else 1
