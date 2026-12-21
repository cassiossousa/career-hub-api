"""Fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping

import httpx
import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers import (
    RemoteBoardsFetcher,
    build_fetchers,
)
from job_tracker_api.infrastructure.ingestion_fetchers_br import (
    EmpregosComBrFetcher,
    GupyFetcher,
)
from job_tracker_api.infrastructure.ingestion_fetchers_google import (
    GoogleJobsConfig,
    GoogleJobsFetcher,
)
from job_tracker_api.infrastructure.ingestion_fetchers_solides import SolidesFetcher
from job_tracker_api.infrastructure.ingestion_parsers_empregos import EMPREGOS_SEARCH_URL
from job_tracker_api.infrastructure.ingestion_parsers_remoteok import REMOTEOK_API_URL
from job_tracker_api.infrastructure.ingestion_parsers_remotive import REMOTIVE_API_URL
from job_tracker_api.infrastructure.ingestion_parsers_weworkremotely import (
    WEWORKREMOTELY_PROGRAMMING_RSS,
)

from .fetcher_fakes import FakeHttp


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
    http = FakeHttp()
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


def test_remote_boards_fetcher_aggregates_all_feeds() -> None:
    http = FakeHttp()
    http.queue_get(REMOTEOK_API_URL, "[]")
    empty_rss = '<?xml version="1.0"?><rss><channel></channel></rss>'
    http.queue_get(WEWORKREMOTELY_PROGRAMMING_RSS, empty_rss)
    http.queue_get(REMOTIVE_API_URL, json.dumps({"jobs": []}))
    assert RemoteBoardsFetcher(http).fetch() == ()
    assert http.get_calls == [REMOTEOK_API_URL, WEWORKREMOTELY_PROGRAMMING_RSS, REMOTIVE_API_URL]


def test_build_fetchers_registry() -> None:
    fetchers = build_fetchers(FakeHttp())
    assert isinstance(fetchers[JobSource.REMOTE], RemoteBoardsFetcher)
    assert isinstance(fetchers[JobSource.SOLIDES], SolidesFetcher)
    assert isinstance(fetchers[JobSource.GUPY], GupyFetcher)
    assert isinstance(fetchers[JobSource.GOOGLE_JOBS], GoogleJobsFetcher)
    assert fetchers[JobSource.MANUAL].fetch() == ()


def test_build_fetchers_disabled_marks_live_sources_unsupported() -> None:
    fetchers = build_fetchers(FakeHttp(), live=False)
    for source in (
        JobSource.REMOTE,
        JobSource.SOLIDES,
        JobSource.EMPREGOS_COM_BR,
        JobSource.CASA_DO_TRABALHADOR,
        JobSource.GUPY,
        JobSource.GOOGLE_JOBS,
        JobSource.ASHBY,
    ):
        with pytest.raises(IngestionUnsupportedError, match="live fetching disabled"):
            fetchers[source].fetch()
    # Non-feed sources keep their honest behavior: manual stays empty.
    assert fetchers[JobSource.MANUAL].fetch() == ()


def test_empregos_fetcher_keywords_query_and_dedup() -> None:
    http = FakeHttp()
    seen_keywords: list[str] = []

    def handler(url: str, payload: object, headers: Mapping[str, str] | None) -> httpx.Response:
        body = payload if isinstance(payload, dict) else {}
        keyword = str(body.get("keyword"))
        seen_keywords.append(keyword)
        ref = 1 if keyword == "python" else 2
        return httpx.Response(200, text=json.dumps({"jobPostingCollection": [_empregos_item(ref)]}))

    http.set_post_handler(handler)
    jobs = EmpregosComBrFetcher(http, keywords=("python", "dev")).fetch()
    assert seen_keywords == ["python", "dev"]
    assert [j.external_id for j in jobs] == ["empregos-1", "empregos-2"]


def test_empregos_fetcher_keywords_dedup_overlap() -> None:
    http = FakeHttp()

    def handler(url: str, payload: object, headers: Mapping[str, str] | None) -> httpx.Response:
        return httpx.Response(200, text=json.dumps({"jobPostingCollection": [_empregos_item(7)]}))

    http.set_post_handler(handler)
    jobs = EmpregosComBrFetcher(http, keywords=("a", "b")).fetch()
    assert len(jobs) == 1


def _serpapi_url(query: str, api_key: str = "k") -> str:
    from urllib.parse import urlencode

    from job_tracker_api.infrastructure.ingestion_parsers_google import (
        SERPAPI_SEARCH_URL,
    )

    params = {"engine": "google_jobs", "q": query, "api_key": api_key, "gl": "br"}
    return f"{SERPAPI_SEARCH_URL}?{urlencode(params)}"


def test_google_jobs_fetcher_match_query_adds_billed_query() -> None:
    http = FakeHttp()
    empty = json.dumps({"jobs_results": []})
    primary = _serpapi_url("backend dev")
    match = _serpapi_url("python fastapi")
    http.queue_get(primary, empty)
    http.queue_get(match, empty)
    jobs = GoogleJobsFetcher(
        http,
        config=GoogleJobsConfig(api_key="k", query="backend dev", match_query="python fastapi"),
    ).fetch()
    assert jobs == ()
    assert http.get_calls == [primary, match]


def test_google_jobs_fetcher_without_match_query_single_query() -> None:
    http = FakeHttp()
    url = _serpapi_url("dev")
    http.queue_get(url, json.dumps({"jobs_results": []}))
    GoogleJobsFetcher(http, config=GoogleJobsConfig(api_key="k", query="dev")).fetch()
    assert http.get_calls == [url]
