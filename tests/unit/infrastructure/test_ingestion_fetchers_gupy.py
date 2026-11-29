"""Gupy fetcher orchestration tests with a stubbed HTTP layer (no network)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_br import GupyFetcher
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient
from job_tracker_api.infrastructure.ingestion_parsers_gupy import (
    GUPY_MAX_PAGES,
    GUPY_PAGE_SIZE,
    GUPY_SEARCH_URL,
)


def _gupy_job(job_id: int) -> dict[str, object]:
    return {
        "id": job_id,
        "name": f"Dev {job_id}",
        "careerPageName": "Acme",
        "city": "São Paulo",
        "state": "SP",
        "workplaceType": "on-site",
        "type": "vacancy_type_effective",
        "publishedDate": "2026-11-29T03:05:06.722Z",
        "jobUrl": f"https://acme.gupy.io/job/{job_id}",
        "description": "<p>Build</p>",
    }


def _page(*jobs: dict[str, object]) -> dict[str, object]:
    return {"data": list(jobs), "pagination": {"total": 1, "limit": 100, "offset": 0}}


class _StubHttp(PoliteHttpClient):
    def __init__(self, responses: Mapping[str, object]) -> None:
        self._responses = responses
        self.calls: list[str] = []

    def get_json(self, url: str) -> object:
        self.calls.append(url)
        if url not in self._responses:
            raise FetchError(f"unexpected GET {url}")
        return self._responses[url]


def _page_url(page: int) -> str:
    offset = page * GUPY_PAGE_SIZE
    return f"{GUPY_SEARCH_URL}?limit={GUPY_PAGE_SIZE}&offset={offset}"


class TestGupyFetcher:
    def test_source_and_partial_enumeration(self) -> None:
        fetcher = GupyFetcher(_StubHttp({}))
        assert fetcher.source is JobSource.GUPY
        assert fetcher.full_enumeration is False

    def test_fetches_until_short_page(self) -> None:
        full = _page(*[_gupy_job(i) for i in range(GUPY_PAGE_SIZE)])
        short = _page(_gupy_job(999))
        http = _StubHttp({_page_url(0): full, _page_url(1): short})
        items = GupyFetcher(http).fetch()
        assert len(items) == GUPY_PAGE_SIZE + 1
        assert items[-1].external_id == "gupy:999"
        assert http.calls == [_page_url(0), _page_url(1)]

    def test_stops_at_page_cap(self) -> None:
        responses = {
            _page_url(p): _page(*[_gupy_job(p * GUPY_PAGE_SIZE + i) for i in range(GUPY_PAGE_SIZE)])
            for p in range(GUPY_MAX_PAGES)
        }
        http = _StubHttp(responses)
        items = GupyFetcher(http).fetch()
        assert len(items) == GUPY_PAGE_SIZE * GUPY_MAX_PAGES
        assert len(http.calls) == GUPY_MAX_PAGES

    def test_empty_first_page_returns_empty(self) -> None:
        http = _StubHttp({_page_url(0): _page()})
        assert GupyFetcher(http).fetch() == ()

    def test_http_failure_surfaces_fetch_error(self) -> None:
        with pytest.raises(FetchError, match="gupy page 1 failed"):
            GupyFetcher(_StubHttp({})).fetch()

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp({_page_url(0): {"unexpected": True}})
        with pytest.raises(FetchError, match="gupy parse failed"):
            GupyFetcher(http).fetch()

    def test_items_are_ingested_jobs(self) -> None:
        http = _StubHttp({_page_url(0): _page(_gupy_job(1))})
        (item,) = GupyFetcher(http).fetch()
        assert isinstance(item, IngestedJob)
        assert item.company == "Acme"
