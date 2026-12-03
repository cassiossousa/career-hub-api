"""Google Jobs fetcher tests: config gate, paging, key scrubbing (no network)."""

from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import parse_qs, urlsplit

import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_google import (
    GoogleJobsConfig,
    GoogleJobsFetcher,
)
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient
from job_tracker_api.infrastructure.ingestion_parsers_google import (
    GOOGLE_JOBS_MAX_PAGES,
    SERPAPI_SEARCH_URL,
)

API_KEY = "test-key"


def _job(job_id: str) -> dict[str, object]:
    return {
        "job_id": job_id,
        "title": f"Dev {job_id}",
        "company_name": "Acme",
        "location": "Remote",
        "apply_options": [{"title": "Acme", "link": f"https://acme.com/{job_id}"}],
    }


def _page(*jobs: dict[str, object], token: str | None = None) -> dict[str, object]:
    payload: dict[str, object] = {"jobs_results": list(jobs)}
    if token is not None:
        payload["serpapi_pagination"] = {"next_page_token": token}
    return payload


class _StubHttp(PoliteHttpClient):
    def __init__(
        self,
        responses: Iterable[object] | None = None,
        error: FetchError | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._error = error
        self.calls: list[str] = []

    def get_json(self, url: str) -> object:
        self.calls.append(url)
        if self._error is not None:
            raise self._error
        if not self._responses:
            raise FetchError(f"unexpected GET {url}")
        return self._responses.pop(0)


def _fetcher(
    http: PoliteHttpClient,
    *,
    api_key: str = API_KEY,
    query: str = "desenvolvedor",
    location: str = "",
    gl: str = "br",
) -> GoogleJobsFetcher:
    return GoogleJobsFetcher(
        http,
        config=GoogleJobsConfig(api_key=api_key, query=query, location=location, gl=gl),
    )


class TestGoogleJobsFetcher:
    def test_source_and_partial_enumeration(self) -> None:
        fetcher = _fetcher(_StubHttp())
        assert fetcher.source is JobSource.GOOGLE_JOBS
        assert fetcher.full_enumeration is False

    def test_unconfigured_key_is_unsupported(self) -> None:
        http = _StubHttp()
        with pytest.raises(IngestionUnsupportedError, match="API_KEY"):
            _fetcher(http, api_key="").fetch()
        assert http.calls == []

    def test_unconfigured_query_is_unsupported(self) -> None:
        http = _StubHttp()
        with pytest.raises(IngestionUnsupportedError, match="QUERY"):
            _fetcher(http, query="   ").fetch()
        assert http.calls == []

    def test_fetches_pages_until_token_exhausted(self) -> None:
        http = _StubHttp(
            [
                _page(_job("j1"), token="tok-2"),
                _page(_job("j2")),
            ]
        )
        items = _fetcher(http).fetch()
        assert [i.external_id for i in items] == ["google:j1", "google:j2"]
        assert len(http.calls) == 2
        first = parse_qs(urlsplit(http.calls[0]).query)
        assert first["engine"] == ["google_jobs"]
        assert first["q"] == ["desenvolvedor"]
        assert first["api_key"] == [API_KEY]
        assert first["gl"] == ["br"]
        second = parse_qs(urlsplit(http.calls[1]).query)
        assert second["next_page_token"] == ["tok-2"]

    def test_respects_page_cap(self) -> None:
        http = _StubHttp([_page(_job("j"), token=f"tok-{i}") for i in range(10)])
        _fetcher(http).fetch()
        assert len(http.calls) == GOOGLE_JOBS_MAX_PAGES

    def test_optional_location_is_sent(self) -> None:
        http = _StubHttp([_page(_job("j1"))])
        _fetcher(http, location="São Paulo, Brazil").fetch()
        params = parse_qs(urlsplit(http.calls[0]).query)
        assert params["location"] == ["São Paulo, Brazil"]

    def test_http_error_is_scrubbed_of_api_key(self) -> None:
        leaking_url = f"{SERPAPI_SEARCH_URL}?api_key={API_KEY}&engine=google_jobs"
        http = _StubHttp(error=FetchError(f"GET {leaking_url} failed: boom"))
        with pytest.raises(FetchError) as excinfo:
            _fetcher(http).fetch()
        assert API_KEY not in str(excinfo.value)
        assert "***" in str(excinfo.value)

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp([{"jobs_results": "nope"}])
        with pytest.raises(FetchError, match="parse failed"):
            _fetcher(http).fetch()
