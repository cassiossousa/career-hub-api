"""Google Jobs fetcher via the SerpApi ``google_jobs`` engine.

Config-gated: requires ``INGESTION_GOOGLE_JOBS_API_KEY`` (SerpApi key)
and ``INGESTION_GOOGLE_JOBS_QUERY``; empty config raises
``IngestionUnsupportedError`` so runs are recorded honestly. The API key
travels in the query string, so ``FetchError`` messages are scrubbed
before they can reach ``ingestion_runs.error`` or logs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlencode

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionUnsupportedError,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_parsers_google import (
    GOOGLE_JOBS_MAX_PAGES,
    SERPAPI_SEARCH_URL,
    google_jobs_next_token,
    parse_google_jobs,
)


@dataclass(frozen=True, slots=True)
class GoogleJobsConfig:
    """SerpApi ``google_jobs`` engine configuration."""

    api_key: str
    query: str
    location: str = ""
    gl: str = "br"
    match_query: str = ""


class GoogleJobsFetcher:
    """Aggregates Google Jobs results for configured queries.

    ``match_query`` (opt-in) adds a second SerpApi query — each query costs
    billed requests, so it defaults off. Google's own ranking orders both
    result sets; ordering is ingest-time prioritization only, never a
    persisted score (ADR 0015).
    """

    source = JobSource.GOOGLE_JOBS
    # Query-scoped and page-capped — absence proves nothing.
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient, *, config: GoogleJobsConfig) -> None:
        self._http = http
        self._api_key = config.api_key
        self._queries = (config.query.strip(),) + (
            (config.match_query.strip(),) if config.match_query.strip() else ()
        )
        self._location = config.location
        self._gl = config.gl

    def fetch(self) -> tuple[IngestedJob, ...]:
        if not self._api_key or not self._queries[0]:
            raise IngestionUnsupportedError(
                "google_jobs: requires INGESTION_GOOGLE_JOBS_API_KEY "
                "and INGESTION_GOOGLE_JOBS_QUERY"
            )
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for query in self._queries:
            self._fetch_query(query, seen, items)
        return tuple(items)

    def _fetch_query(self, query: str, seen: set[str], items: list[IngestedJob]) -> None:
        token: str | None = None
        for _ in range(GOOGLE_JOBS_MAX_PAGES):
            payload, page_jobs = self._fetch_page(query, token)
            self._collect(page_jobs, seen, items)
            token = google_jobs_next_token(payload)
            if token is None:
                break

    def _fetch_page(self, query: str, token: str | None) -> tuple[object, tuple[IngestedJob, ...]]:
        try:
            payload = self._http.get_json(self._page_url(query, token))
        except FetchError as exc:
            raise FetchError(_scrub_key(str(exc), self._api_key)) from exc
        try:
            jobs = parse_google_jobs(payload, now=datetime.now(UTC))
        except ValueError as exc:
            raise FetchError(f"google_jobs parse failed: {exc}") from exc
        return payload, jobs

    @staticmethod
    def _collect(
        page_jobs: tuple[IngestedJob, ...], seen: set[str], items: list[IngestedJob]
    ) -> None:
        for item in page_jobs:
            key = item.external_id or item.url
            if key not in seen:
                seen.add(key)
                items.append(item)

    def _page_url(self, query: str, token: str | None) -> str:
        params: dict[str, str] = {
            "engine": "google_jobs",
            "q": query,
            "api_key": self._api_key,
            "gl": self._gl,
        }
        if self._location:
            params["location"] = self._location
        if token:
            params["next_page_token"] = token
        return f"{SERPAPI_SEARCH_URL}?{urlencode(params)}"


def _scrub_key(message: str, api_key: str) -> str:
    return message.replace(api_key, "***")
