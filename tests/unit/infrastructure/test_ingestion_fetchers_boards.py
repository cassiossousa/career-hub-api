"""Greenhouse/Lever board fetcher orchestration + registry (no network)."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_boards import (
    GreenhouseBoardsFetcher,
    LeverBoardsFetcher,
    board_fetchers,
)
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient
from job_tracker_api.infrastructure.ingestion_parsers_boards import GREENHOUSE_BOARD_URL
from job_tracker_api.infrastructure.ingestion_parsers_lever import LEVER_BOARD_URL

GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 101,
            "title": "Backend Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
            "location": {"name": "Remote - US"},
            "content": "<p>Build <b>APIs</b> &amp; services</p>",
            "updated_at": "2025-05-01T12:00:00-04:00",
        },
        {"id": 102, "title": "", "absolute_url": "https://x", "location": {}},
    ]
}

LEVER_PAYLOAD = [
    {
        "id": "abc-123",
        "text": "Frontend Developer",
        "hostedUrl": "https://jobs.lever.co/globex/abc-123",
        "categories": {"location": "Berlin", "workplaceType": "remote"},
        "descriptionPlain": "React and TypeScript",
        "createdAt": 1746057600000,
    },
    {"id": "def-456"},
]


class _StubHttp(PoliteHttpClient):
    def __init__(self, responses: dict[str, object]) -> None:
        self._responses = responses
        self.calls: list[str] = []

    def get_json(self, url: str) -> object:
        self.calls.append(url)
        if url not in self._responses:
            raise FetchError(f"unexpected GET {url}")
        return self._responses[url]


class TestGreenhouseBoardsFetcher:
    def test_empty_config_is_unsupported(self) -> None:
        fetcher = GreenhouseBoardsFetcher(_StubHttp({}), ())
        with pytest.raises(IngestionUnsupportedError):
            fetcher.fetch()

    def test_fetches_all_boards(self) -> None:
        http = _StubHttp(
            {
                GREENHOUSE_BOARD_URL.format(board="acme"): GREENHOUSE_PAYLOAD,
                GREENHOUSE_BOARD_URL.format(board="initech"): {"jobs": []},
            }
        )
        items = GreenhouseBoardsFetcher(http, ("acme", "initech")).fetch()
        assert len(items) == 1
        assert http.calls == [
            GREENHOUSE_BOARD_URL.format(board="acme"),
            GREENHOUSE_BOARD_URL.format(board="initech"),
        ]

    def test_parser_binds_each_board(self) -> None:
        initech_job = {**GREENHOUSE_PAYLOAD["jobs"][0], "id": 201}
        http = _StubHttp(
            {
                GREENHOUSE_BOARD_URL.format(board="acme"): GREENHOUSE_PAYLOAD,
                GREENHOUSE_BOARD_URL.format(board="initech"): {"jobs": [initech_job]},
            }
        )
        items = GreenhouseBoardsFetcher(http, ("acme", "initech")).fetch()
        assert {item.external_id for item in items} == {"acme:101", "initech:201"}

    def test_rejects_invalid_board_token(self) -> None:
        fetcher = GreenhouseBoardsFetcher(_StubHttp({}), ("bad board!",))
        with pytest.raises(FetchError):
            fetcher.fetch()

    def test_board_failure_surfaces_fetch_error(self) -> None:
        fetcher = GreenhouseBoardsFetcher(_StubHttp({}), ("acme",))
        with pytest.raises(FetchError, match="acme"):
            fetcher.fetch()


class TestLeverBoardsFetcher:
    def test_empty_config_is_unsupported(self) -> None:
        fetcher = LeverBoardsFetcher(_StubHttp({}), ())
        with pytest.raises(IngestionUnsupportedError):
            fetcher.fetch()

    def test_fetches_company_postings(self) -> None:
        http = _StubHttp({LEVER_BOARD_URL.format(company="globex"): LEVER_PAYLOAD})
        items = LeverBoardsFetcher(http, ("globex",)).fetch()
        assert len(items) == 1
        assert items[0].external_id == "globex:abc-123"

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp({LEVER_BOARD_URL.format(company="globex"): {"not": "a list"}})
        with pytest.raises(FetchError, match="globex"):
            LeverBoardsFetcher(http, ("globex",)).fetch()


class TestBoardFetchersRegistry:
    def test_registers_both_sources(self) -> None:
        fetchers = board_fetchers(_StubHttp({}), greenhouse_boards=(), lever_companies=())
        assert set(fetchers) == {JobSource.GREENHOUSE, JobSource.LEVER}

    def test_json_serialization_roundtrip(self) -> None:
        # Guard: payloads must be JSON-serializable for PoliteHttpClient.get_json.
        json.dumps(GREENHOUSE_PAYLOAD)
        json.dumps(LEVER_PAYLOAD)
