"""Brazilian-source fetchers: Empregos.com.br, Cate SP, Gupy.

Split from ``ingestion_fetchers`` to keep modules under the length cap;
the Sólides MCP fetcher lives in ``ingestion_fetchers_solides``, the
remote-board fetcher, unsupported/empty fetchers, and the
``build_fetchers`` registry stay in ``ingestion_fetchers``. See
``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_parsers import dedupe_jobs
from job_tracker_api.infrastructure.ingestion_parsers_cate import (
    CATE_AJAX_URL,
    CATE_LISTING_URL,
    parse_cate_vaga_detail_parts,
    parse_cate_vagas,
)
from job_tracker_api.infrastructure.ingestion_parsers_empregos import (
    EMPREGOS_MAX_KEYWORDS,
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

# Listing cards carry only address + tag chips; the real description lives
# behind a per-vaga ajax call. Cap detail fetches so a large board cannot
# turn one run into hundreds of requests (politeness).
CATE_MAX_PAGES = 60
CATE_MAX_DETAIL_FETCHES = 150


class EmpregosComBrFetcher:
    """Empregos.com.br public elasticsearch-backed search API.

    ``keywords`` enables match-aware mode (config-gated): each keyword
    queries ES relevance order separately, results are deduped, and the
    API's own ``score`` rides on ``IngestedJob.source_score`` for
    ingest-time prioritization only — never persisted (ADR 0015).
    """

    source = JobSource.EMPREGOS_COM_BR
    # Page-capped window over ~100k postings — absence proves nothing.
    full_enumeration = False

    def __init__(
        self,
        http: PoliteHttpClient,
        *,
        keywords: tuple[str, ...] = (),
    ) -> None:
        self._http = http
        self._keywords = tuple(k.strip() for k in keywords if k.strip())[:EMPREGOS_MAX_KEYWORDS]

    def _page(self, keyword: str, page: int) -> tuple[IngestedJob, ...]:
        body = {
            "keyword": keyword,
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
            return parse_empregos_search(payload)
        except ValueError as exc:
            raise FetchError(f"empregos parse failed: {exc}") from exc

    def fetch(self) -> tuple[IngestedJob, ...]:
        jobs: list[IngestedJob] = []
        seen: set[str] = set()
        for keyword in self._keywords or ("",):
            for page in range(1, EMPREGOS_MAX_PAGES + 1):
                page_jobs = self._page(keyword, page)
                dedupe_jobs(jobs, seen, page_jobs)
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
            html, page_jobs = self._page(page)
            jobs.extend(page_jobs)
            last_page = max(last_page, _cate_last_page(html))
            if page >= last_page or not page_jobs:
                break
        return tuple(self._enrich_details(jobs))

    def _page(self, page: int) -> tuple[str, tuple[IngestedJob, ...]]:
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
            return html, parse_cate_vagas(html)
        except Exception as exc:
            raise FetchError(f"cate parse failed on page {page}: {exc}") from exc

    def _enrich_details(self, jobs: list[IngestedJob]) -> list[IngestedJob]:
        """Fetch each vaga's sidebar description and merge it in.

        Listing cards carry only address + tag chips; the real posting
        text lives behind ``get_vaga_descricao_sidebar`` (the item's own
        ``url``). Detail failures degrade to the listing description —
        they never fail the run. Capped for politeness.
        """
        enriched: list[IngestedJob] = []
        calls = 0
        for item in jobs:
            if calls >= CATE_MAX_DETAIL_FETCHES:
                enriched.append(item)
                continue
            calls += 1
            html = self._detail_html(item)
            enriched.append(self._merge_detail(item, html) if html is not None else item)
        return enriched

    def _detail_html(self, item: IngestedJob) -> str | None:
        try:
            payload = json.loads(
                self._http.get_text(item.url, headers={"Referer": CATE_LISTING_URL})
            )
        except (FetchError, ValueError):
            return None
        html = payload.get("html") if isinstance(payload, dict) else None
        return html if isinstance(html, str) else None

    @staticmethod
    def _merge_detail(item: IngestedJob, html: str) -> IngestedJob:
        detail, emphasized = parse_cate_vaga_detail_parts(html)
        if not detail:
            return item
        merged = "\n\n".join(part for part in (item.description, detail) if part)
        return replace(item, description=merged, emphasized=item.emphasized + emphasized)


class GupyFetcher:
    """Gupy public job portal — aggregates every Gupy-hosted employer."""

    source = JobSource.GUPY
    # Page-capped window over ~80k postings, newest-first.
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def _page(self, page: int) -> tuple[IngestedJob, ...]:
        offset = page * GUPY_PAGE_SIZE
        url = f"{GUPY_SEARCH_URL}?limit={GUPY_PAGE_SIZE}&offset={offset}"
        try:
            payload = self._http.get_json(url)
        except FetchError as exc:
            raise FetchError(f"gupy page {page + 1} failed: {exc}") from exc
        try:
            return parse_gupy_jobs(payload)
        except ValueError as exc:
            raise FetchError(f"gupy parse failed: {exc}") from exc

    def fetch(self) -> tuple[IngestedJob, ...]:
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for page in range(GUPY_MAX_PAGES):
            page_jobs = self._page(page)
            dedupe_jobs(items, seen, page_jobs)
            if len(page_jobs) < GUPY_PAGE_SIZE:
                break
        return tuple(items)


def _cate_last_page(html: str) -> int:
    pages = [int(p) for p in re.findall(r"[?&]pagina=(\d+)", html)]
    return max(pages) if pages else 1
