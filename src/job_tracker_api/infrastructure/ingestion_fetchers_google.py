"""Google Jobs fetcher via the SerpApi ``google_jobs`` engine.

Config-gated: requires ``INGESTION_GOOGLE_JOBS_API_KEY`` (SerpApi key)
and ``INGESTION_GOOGLE_JOBS_QUERY``; empty config raises
``IngestionUnsupportedError`` so runs are recorded honestly. The API key
travels in the query string, so ``FetchError`` messages are scrubbed
before they can reach ``ingestion_runs.error`` or logs.
"""

from __future__ import annotations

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


class GoogleJobsFetcher:
    """Aggregates Google Jobs results for one configured query."""

    source = JobSource.GOOGLE_JOBS
    # Query-scoped and page-capped — absence proves nothing.
    full_enumeration = False

    def __init__(
        self,
        http: PoliteHttpClient,
        *,
        api_key: str,
        query: str,
        location: str = "",
        gl: str = "br",
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._query = query
        self._location = location
        self._gl = gl

    def fetch(self) -> tuple[IngestedJob, ...]:
        if not self._api_key or not self._query.strip():
            raise IngestionUnsupportedError(
                "google_jobs: requires INGESTION_GOOGLE_JOBS_API_KEY "
                "and INGESTION_GOOGLE_JOBS_QUERY"
            )
        items: list[IngestedJob] = []
        seen: set[str] = set()
        token: str | None = None
        for _ in range(GOOGLE_JOBS_MAX_PAGES):
            try:
                payload = self._http.get_json(self._page_url(token))
            except FetchError as exc:
                raise FetchError(_scrub_key(str(exc), self._api_key)) from exc
            try:
                page_jobs = parse_google_jobs(payload)
            except ValueError as exc:
                raise FetchError(f"google_jobs parse failed: {exc}") from exc
            for item in page_jobs:
                key = item.external_id or item.url
                if key not in seen:
                    seen.add(key)
                    items.append(item)
            token = google_jobs_next_token(payload)
            if token is None:
                break
        return tuple(items)

    def _page_url(self, token: str | None) -> str:
        params: dict[str, str] = {
            "engine": "google_jobs",
            "q": self._query,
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
