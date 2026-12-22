"""Fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from urllib.parse import urlencode

import httpx
import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError, JobFetcher
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers import (
    FetcherTuning,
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
from job_tracker_api.infrastructure.ingestion_http import FetchError
from job_tracker_api.infrastructure.ingestion_parsers_empregos import EMPREGOS_SEARCH_URL
from job_tracker_api.infrastructure.ingestion_parsers_google import SERPAPI_SEARCH_URL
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


def test_build_fetchers_sources_gates_zero_config_fetchers() -> None:
    """INGESTION_SOURCES opt-in: only listed zero-config sources register."""
    fetchers = build_fetchers(FakeHttp(), sources=frozenset({JobSource.SOLIDES}))
    assert JobSource.SOLIDES in fetchers
    assert JobSource.MANUAL in fetchers
    for gated in (
        JobSource.REMOTE,
        JobSource.EMPREGOS_COM_BR,
        JobSource.CASA_DO_TRABALHADOR,
        JobSource.GUPY,
    ):
        assert gated not in fetchers
    # Config-gated sources stay registered — their own INGESTION_* config
    # decides whether they succeed or record an honest failed run.
    assert JobSource.GREENHOUSE in fetchers
    assert JobSource.GOOGLE_JOBS in fetchers


def test_build_fetchers_live_disabled_keeps_gated_sources_out() -> None:
    fetchers = build_fetchers(FakeHttp(), live=False, sources=frozenset({JobSource.SOLIDES}))
    assert JobSource.GUPY not in fetchers
    with pytest.raises(IngestionUnsupportedError, match="live fetching disabled"):
        fetchers[JobSource.SOLIDES].fetch()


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
        with pytest.raises(
            IngestionUnsupportedError, match=rf"^{source.value}: live fetching disabled$"
        ):
            fetchers[source].fetch()
    # Non-feed sources keep their honest behavior: manual stays empty.
    assert fetchers[JobSource.MANUAL].fetch() == ()


def test_build_fetchers_unsupported_reasons() -> None:
    fetchers = build_fetchers(FakeHttp())
    with pytest.raises(IngestionUnsupportedError, match="candidate-login-gated"):
        fetchers[JobSource.SINE_BAHIA].fetch()
    with pytest.raises(IngestionUnsupportedError, match="not ingestible"):
        fetchers[JobSource.OTHER].fetch()


def _wiring_fetchers(http: FakeHttp) -> dict[JobSource, JobFetcher]:
    """Fetchers wired with every optional source configured."""
    primary_params = {
        "engine": "google_jobs",
        "q": "dev",
        "api_key": "key",
        "gl": "us",
        "location": "sao paulo",
    }
    http.queue_get(f"{SERPAPI_SEARCH_URL}?{urlencode(primary_params)}", '{"jobs_results": []}')
    return build_fetchers(
        http,
        tuning=FetcherTuning(
            greenhouse_boards=("acme",),
            lever_companies=("globex",),
            ashby_orgs=("acme-corp",),
            google_jobs_api_key="key",
            google_jobs_query="dev",
            google_jobs_location="sao paulo",
            google_jobs_gl="us",
            google_jobs_match_query="python",
            empregos_keywords=("python",),
        ),
    )


def test_build_fetchers_wires_http_and_tuning() -> None:
    """Every configured fetcher must reach the HTTP layer.

    FakeHttp raises FetchError on unqueued requests, so a fetch() that
    raises FetchError proves the http client (and required config) was
    wired through — a dropped argument crashes differently or reports the
    source unsupported instead.
    """
    http = FakeHttp()
    fetchers = _wiring_fetchers(http)
    for source in (
        JobSource.REMOTE,
        JobSource.SOLIDES,
        JobSource.EMPREGOS_COM_BR,
        JobSource.CASA_DO_TRABALHADOR,
        JobSource.GUPY,
        JobSource.GREENHOUSE,
        JobSource.LEVER,
        JobSource.ASHBY,
    ):
        with pytest.raises(FetchError):
            fetchers[source].fetch()
    # Empregos match-aware mode must carry the configured keyword.
    empregos_posts = [p for p in http.posts if p[0] == EMPREGOS_SEARCH_URL]
    assert len(empregos_posts) == 1
    empregos_body = empregos_posts[0][1]
    assert isinstance(empregos_body, dict)
    assert empregos_body["keyword"] == "python"


def test_build_fetchers_wires_google_jobs_params() -> None:
    """Google Jobs must carry api_key/gl/location on primary and match queries."""
    http = FakeHttp()
    fetchers = _wiring_fetchers(http)
    calls_before = len(http.get_calls)
    # Primary query is queued; the match query is not, so fetch() raises.
    with pytest.raises(FetchError):
        fetchers[JobSource.GOOGLE_JOBS].fetch()
    google_calls = http.get_calls[calls_before:]
    assert len(google_calls) == 2
    for url in google_calls:
        assert "api_key=key" in url
        assert "gl=us" in url
        assert "location=sao+paulo" in url
    assert "q=dev" in google_calls[0]
    assert "q=python" in google_calls[1]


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
