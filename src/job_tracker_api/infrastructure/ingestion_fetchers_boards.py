"""Greenhouse, Lever, and Ashby board fetchers (config-driven, ADR 0036).

Each configured board token / company slug becomes one HTTP GET against
the provider's public JSON API — the same endpoints jobfit uses. An
empty configuration makes ``fetch()`` raise ``IngestionUnsupportedError``
so ``run_all`` records an honest failed run instead of scraping nothing.
Both fetchers set ``full_enumeration=False``: a config edit must never
mass-close jobs whose boards were removed from the list.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionUnsupportedError,
    JobFetcher,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion_parsers import dedupe_jobs
from job_tracker_api.infrastructure.ingestion_parsers_ashby import (
    ASHBY_BOARD_URL,
    parse_ashby_board,
)
from job_tracker_api.infrastructure.ingestion_parsers_boards import (
    GREENHOUSE_BOARD_URL,
    parse_greenhouse_board,
)
from job_tracker_api.infrastructure.ingestion_parsers_lever import (
    LEVER_BOARD_URL,
    parse_lever_board,
)

_BOARD_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")

BoardParser = Callable[[object], tuple[IngestedJob, ...]]


def _greenhouse_parser(board: str) -> BoardParser:
    def parse(payload: object) -> tuple[IngestedJob, ...]:
        return parse_greenhouse_board(payload, board=board)

    return parse


def _lever_parser(company: str) -> BoardParser:
    def parse(payload: object) -> tuple[IngestedJob, ...]:
        return parse_lever_board(payload, company=company)

    return parse


def _ashby_parser(org: str) -> BoardParser:
    def parse(payload: object) -> tuple[IngestedJob, ...]:
        return parse_ashby_board(payload, org=org)

    return parse


def _board_payload(http: PoliteHttpClient, url: str, label: str) -> object:
    try:
        return http.get_json(url)
    except FetchError as exc:
        raise FetchError(f"{label} failed: {exc}") from exc


def _board_jobs(payload: object, label: str, parse: BoardParser) -> tuple[IngestedJob, ...]:
    try:
        return parse(payload)
    except ValueError as exc:
        raise FetchError(f"{label} parse failed: {exc}") from exc


def _check_token(token: str, noun: str, label: str) -> None:
    if not _BOARD_TOKEN.match(token):
        raise FetchError(f"{label}: invalid {noun} {token!r}")


class GreenhouseBoardsFetcher:
    """Aggregates every configured Greenhouse board under ``JobSource.GREENHOUSE``."""

    source = JobSource.GREENHOUSE
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient, boards: tuple[str, ...]) -> None:
        self._http = http
        self._boards = boards

    def fetch(self) -> tuple[IngestedJob, ...]:
        if not self._boards:
            raise IngestionUnsupportedError("greenhouse: no boards configured")
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for board in self._boards:
            _check_token(board, "board token", "greenhouse")
            label = f"greenhouse board {board}"
            url = GREENHOUSE_BOARD_URL.format(board=board)
            payload = _board_payload(self._http, url, label)
            page_jobs = _board_jobs(payload, label, _greenhouse_parser(board))
            dedupe_jobs(items, seen, page_jobs)
        return tuple(items)


class LeverBoardsFetcher:
    """Aggregates every configured Lever company under ``JobSource.LEVER``."""

    source = JobSource.LEVER
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient, companies: tuple[str, ...]) -> None:
        self._http = http
        self._companies = companies

    def fetch(self) -> tuple[IngestedJob, ...]:
        if not self._companies:
            raise IngestionUnsupportedError("lever: no companies configured")
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for company in self._companies:
            _check_token(company, "company slug", "lever")
            label = f"lever company {company}"
            url = LEVER_BOARD_URL.format(company=company)
            payload = _board_payload(self._http, url, label)
            page_jobs = _board_jobs(payload, label, _lever_parser(company))
            dedupe_jobs(items, seen, page_jobs)
        return tuple(items)


class AshbyBoardsFetcher:
    """Aggregates every configured Ashby org under ``JobSource.ASHBY``."""

    source = JobSource.ASHBY
    full_enumeration = False

    def __init__(self, http: PoliteHttpClient, orgs: tuple[str, ...]) -> None:
        self._http = http
        self._orgs = orgs

    def fetch(self) -> tuple[IngestedJob, ...]:
        if not self._orgs:
            raise IngestionUnsupportedError("ashby: no orgs configured")
        items: list[IngestedJob] = []
        seen: set[str] = set()
        for org in self._orgs:
            _check_token(org, "org slug", "ashby")
            label = f"ashby org {org}"
            url = ASHBY_BOARD_URL.format(org=org)
            payload = _board_payload(self._http, url, label)
            page_jobs = _board_jobs(payload, label, _ashby_parser(org))
            dedupe_jobs(items, seen, page_jobs)
        return tuple(items)


def board_fetchers(
    http: PoliteHttpClient,
    *,
    greenhouse_boards: tuple[str, ...],
    lever_companies: tuple[str, ...],
    ashby_orgs: tuple[str, ...] = (),
) -> dict[JobSource, JobFetcher]:
    """Build the board fetchers keyed by JobSource."""
    return {
        JobSource.GREENHOUSE: GreenhouseBoardsFetcher(http, greenhouse_boards),
        JobSource.LEVER: LeverBoardsFetcher(http, lever_companies),
        JobSource.ASHBY: AshbyBoardsFetcher(http, ashby_orgs),
    }
