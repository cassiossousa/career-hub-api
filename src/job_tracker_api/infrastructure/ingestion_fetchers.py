"""Source fetchers: HTTP + parsing -> IngestedJob tuples.

Implemented for real: RemoteOK + WeWorkRemotely (``JobSource.REMOTE``),
Sólides (official public MCP server), Empregos.com.br (public search
API), and Cate SP (Prefeitura de São Paulo vacancies board, backing
``JobSource.CASA_DO_TRABALHADOR``). Gupy (per-company tokens), SINE
Bahia, Google Jobs, and ``other`` have no free deterministic feed —
they return ``IngestionUnsupportedError`` so runs are recorded honestly
as failed instead of fabricating data. See
``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

import json
import re

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionUnsupportedError,
    JobFetcher,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_boards import board_fetchers
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_mcp import (
    McpError,
    McpSession,
)
from job_tracker_api.infrastructure.ingestion_parsers import (
    REMOTEOK_API_URL,
    WEWORKREMOTELY_PROGRAMMING_RSS,
    parse_remoteok,
    parse_weworkremotely,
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
from job_tracker_api.infrastructure.ingestion_parsers_solides import (
    parse_solides_vagas,
)

SOLIDES_MCP_URL = "https://mcp.solides.com.br/ats/candidate"
SOLIDES_PAGE_SIZE = 50
# Bounds per run: remote nationwide + São Paulo capital (non-remote).
SOLIDES_MAX_PAGES_PER_QUERY = 10
CATE_MAX_PAGES = 60


class RemoteBoardsFetcher:
    """Aggregates RemoteOK + WeWorkRemotely under ``JobSource.REMOTE``.

    Strict: if either feed fails the whole fetch fails. A partial remote
    listing cannot prove a posting closed, so ``full_enumeration`` must
    never be claimed on incomplete data.
    """

    source = JobSource.REMOTE
    full_enumeration = True

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        items = list(parse_remoteok(self._http.get_json(REMOTEOK_API_URL)))
        items.extend(parse_weworkremotely(self._http.get_text(WEWORKREMOTELY_PROGRAMMING_RSS)))
        return tuple(items)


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


def _cate_last_page(html: str) -> int:
    pages = [int(p) for p in re.findall(r"[?&]pagina=(\d+)", html)]
    return max(pages) if pages else 1


class UnsupportedFetcher:
    """Fetcher for sources without a deterministic public feed."""

    def __init__(self, source: JobSource, reason: str) -> None:
        self._source = source
        self._reason = reason

    @property
    def source(self) -> JobSource:
        return self._source

    @property
    def full_enumeration(self) -> bool:
        return False

    def fetch(self) -> tuple[IngestedJob, ...]:
        raise IngestionUnsupportedError(f"{self._source.value}: {self._reason}")


class EmptyFetcher:
    """Fetcher for ``manual`` — nothing to scrape, always succeeds empty."""

    source = JobSource.MANUAL
    full_enumeration = False

    def fetch(self) -> tuple[IngestedJob, ...]:
        return ()


_UNSUPPORTED_REASONS = {
    JobSource.GUPY: "per-company career pages; needs a configured company list",
    JobSource.SINE_BAHIA: "candidate-login-gated portal; no public feed",
    JobSource.GOOGLE_JOBS: "requires a configured Google Cloud API key (not enabled)",
    JobSource.OTHER: "catch-all source is not ingestible",
}

_LIVE_FETCH_SOURCES = (
    JobSource.REMOTE,
    JobSource.SOLIDES,
    JobSource.EMPREGOS_COM_BR,
    JobSource.CASA_DO_TRABALHADOR,
    JobSource.GREENHOUSE,
    JobSource.LEVER,
)


def build_fetchers(
    http: PoliteHttpClient,
    *,
    live: bool = True,
    greenhouse_boards: tuple[str, ...] = (),
    lever_companies: tuple[str, ...] = (),
) -> dict[JobSource, JobFetcher]:
    """Registry of fetchers keyed by JobSource.

    ``live=False`` swaps every network-backed fetcher for an
    ``UnsupportedFetcher`` so callers like the API fuzz harness get fast,
    honest failed runs instead of unbounded third-party scraping. Board
    fetchers activate only when their config lists are non-empty.
    """
    fetchers: dict[JobSource, JobFetcher] = {
        JobSource.REMOTE: RemoteBoardsFetcher(http),
        JobSource.SOLIDES: SolidesFetcher(http),
        JobSource.EMPREGOS_COM_BR: EmpregosComBrFetcher(http),
        JobSource.CASA_DO_TRABALHADOR: CateFetcher(http),
        JobSource.MANUAL: EmptyFetcher(),
    }
    fetchers.update(
        board_fetchers(
            http,
            greenhouse_boards=greenhouse_boards,
            lever_companies=lever_companies,
        )
    )
    for source, reason in _UNSUPPORTED_REASONS.items():
        fetchers[source] = UnsupportedFetcher(source, reason)
    if not live:
        for source in _LIVE_FETCH_SOURCES:
            fetchers[source] = UnsupportedFetcher(source, "live fetching disabled")
    return fetchers
