"""Greenhouse/Lever board fetcher orchestration + registry (no network)."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.domain.ingestion import IngestionUnsupportedError
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_boards import (
    AshbyBoardsFetcher,
    GreenhouseBoardsFetcher,
    LeverBoardsFetcher,
    board_fetchers,
)
from job_tracker_api.infrastructure.ingestion_http import FetchError, PoliteHttpClient
from job_tracker_api.infrastructure.ingestion_parsers_ashby import ASHBY_BOARD_URL
from job_tracker_api.infrastructure.ingestion_parsers_boards import GREENHOUSE_BOARD_URL
from job_tracker_api.infrastructure.ingestion_parsers_lever import LEVER_BOARD_URL

from .board_payloads import ASHBY_PAYLOAD, GREENHOUSE_PAYLOAD, LEVER_PAYLOAD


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
        with pytest.raises(IngestionUnsupportedError, match=r"^greenhouse: no boards configured$"):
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
        with pytest.raises(FetchError, match=r"^greenhouse: invalid board token"):
            fetcher.fetch()

    def test_board_failure_surfaces_fetch_error(self) -> None:
        fetcher = GreenhouseBoardsFetcher(_StubHttp({}), ("acme",))
        with pytest.raises(FetchError, match=r"^greenhouse board acme failed"):
            fetcher.fetch()

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp({GREENHOUSE_BOARD_URL.format(board="acme"): {"jobs": "nope"}})
        with pytest.raises(FetchError, match=r"^greenhouse board acme parse failed"):
            GreenhouseBoardsFetcher(http, ("acme",)).fetch()


class TestLeverBoardsFetcher:
    def test_empty_config_is_unsupported(self) -> None:
        fetcher = LeverBoardsFetcher(_StubHttp({}), ())
        with pytest.raises(IngestionUnsupportedError, match=r"^lever: no companies configured$"):
            fetcher.fetch()

    def test_fetches_company_postings(self) -> None:
        http = _StubHttp({LEVER_BOARD_URL.format(company="globex"): LEVER_PAYLOAD})
        items = LeverBoardsFetcher(http, ("globex",)).fetch()
        assert len(items) == 1
        assert items[0].external_id == "globex:abc-123"

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp({LEVER_BOARD_URL.format(company="globex"): {"not": "a list"}})
        with pytest.raises(FetchError, match=r"^lever company globex parse failed"):
            LeverBoardsFetcher(http, ("globex",)).fetch()

    def test_rejects_invalid_company_slug(self) -> None:
        fetcher = LeverBoardsFetcher(_StubHttp({}), ("bad company!",))
        with pytest.raises(FetchError, match=r"^lever: invalid company slug"):
            fetcher.fetch()

    def test_board_failure_surfaces_fetch_error(self) -> None:
        fetcher = LeverBoardsFetcher(_StubHttp({}), ("globex",))
        with pytest.raises(FetchError, match=r"^lever company globex failed"):
            fetcher.fetch()


class TestAshbyBoardsFetcher:
    def test_empty_config_is_unsupported(self) -> None:
        fetcher = AshbyBoardsFetcher(_StubHttp({}), ())
        with pytest.raises(IngestionUnsupportedError, match=r"^ashby: no orgs configured$"):
            fetcher.fetch()

    def test_fetches_org_jobs(self) -> None:
        http = _StubHttp({ASHBY_BOARD_URL.format(org="acme-corp"): ASHBY_PAYLOAD})
        items = AshbyBoardsFetcher(http, ("acme-corp",)).fetch()
        assert len(items) == 1
        assert items[0].external_id == "acme-corp:8fb1615c-34bf-47c4-a1d1-b7b2f836bbd3"
        assert http.calls == [ASHBY_BOARD_URL.format(org="acme-corp")]

    def test_rejects_invalid_org_slug(self) -> None:
        fetcher = AshbyBoardsFetcher(_StubHttp({}), ("bad org!",))
        with pytest.raises(FetchError, match=r"^ashby: invalid org slug"):
            fetcher.fetch()

    def test_malformed_payload_is_fetch_error(self) -> None:
        http = _StubHttp({ASHBY_BOARD_URL.format(org="acme-corp"): {"jobs": "nope"}})
        with pytest.raises(FetchError, match=r"^ashby org acme-corp parse failed"):
            AshbyBoardsFetcher(http, ("acme-corp",)).fetch()

    def test_board_failure_surfaces_fetch_error(self) -> None:
        fetcher = AshbyBoardsFetcher(_StubHttp({}), ("acme-corp",))
        with pytest.raises(FetchError, match=r"^ashby org acme-corp failed"):
            fetcher.fetch()


class TestBoardFetchersRegistry:
    def test_registers_all_sources(self) -> None:
        fetchers = board_fetchers(
            _StubHttp({}), greenhouse_boards=(), lever_companies=(), ashby_orgs=()
        )
        assert set(fetchers) == {JobSource.GREENHOUSE, JobSource.LEVER, JobSource.ASHBY}

    def test_fetchers_are_wired_to_http_and_config(self) -> None:
        http = _StubHttp(
            {
                GREENHOUSE_BOARD_URL.format(board="acme"): GREENHOUSE_PAYLOAD,
                LEVER_BOARD_URL.format(company="globex"): LEVER_PAYLOAD,
                ASHBY_BOARD_URL.format(org="acme-corp"): ASHBY_PAYLOAD,
            }
        )
        fetchers = board_fetchers(
            http,
            greenhouse_boards=("acme",),
            lever_companies=("globex",),
            ashby_orgs=("acme-corp",),
        )
        assert len(fetchers[JobSource.GREENHOUSE].fetch()) == 1
        assert len(fetchers[JobSource.LEVER].fetch()) == 1
        assert len(fetchers[JobSource.ASHBY].fetch()) == 1
        assert len(http.calls) == 3

    def test_json_serialization_roundtrip(self) -> None:
        # Guard: payloads must be JSON-serializable for PoliteHttpClient.get_json.
        json.dumps(GREENHOUSE_PAYLOAD)
        json.dumps(LEVER_PAYLOAD)
        json.dumps(ASHBY_PAYLOAD)
