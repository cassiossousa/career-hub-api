"""Greenhouse and Lever board fetchers (config-driven, ADR 0036).

Each configured board token / company slug becomes one HTTP GET against
the provider's public JSON API — the same endpoints jobfit uses. An
empty configuration makes ``fetch()`` raise ``IngestionUnsupportedError``
so ``run_all`` records an honest failed run instead of scraping nothing.
Both fetchers set ``full_enumeration=False``: a config edit must never
mass-close jobs whose boards were removed from the list.
"""

from __future__ import annotations

import re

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
from job_tracker_api.infrastructure.ingestion_parsers_boards import (
    GREENHOUSE_BOARD_URL,
    LEVER_BOARD_URL,
    parse_greenhouse_board,
    parse_lever_board,
)

_BOARD_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")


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
            if not _BOARD_TOKEN.match(board):
                raise FetchError(f"greenhouse: invalid board token {board!r}")
            url = GREENHOUSE_BOARD_URL.format(board=board)
            try:
                payload = self._http.get_json(url)
            except FetchError as exc:
                raise FetchError(f"greenhouse board {board} failed: {exc}") from exc
            try:
                page_jobs = parse_greenhouse_board(payload, board=board)
            except ValueError as exc:
                raise FetchError(f"greenhouse board {board} parse failed: {exc}") from exc
            for item in page_jobs:
                key = item.external_id or item.url
                if key not in seen:
                    seen.add(key)
                    items.append(item)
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
            if not _BOARD_TOKEN.match(company):
                raise FetchError(f"lever: invalid company slug {company!r}")
            url = LEVER_BOARD_URL.format(company=company)
            try:
                payload = self._http.get_json(url)
            except FetchError as exc:
                raise FetchError(f"lever company {company} failed: {exc}") from exc
            try:
                page_jobs = parse_lever_board(payload, company=company)
            except ValueError as exc:
                raise FetchError(f"lever company {company} parse failed: {exc}") from exc
            for item in page_jobs:
                key = item.external_id or item.url
                if key not in seen:
                    seen.add(key)
                    items.append(item)
        return tuple(items)


def board_fetchers(
    http: PoliteHttpClient,
    *,
    greenhouse_boards: tuple[str, ...],
    lever_companies: tuple[str, ...],
) -> dict[JobSource, JobFetcher]:
    """Build the two board fetchers keyed by JobSource."""
    return {
        JobSource.GREENHOUSE: GreenhouseBoardsFetcher(http, greenhouse_boards),
        JobSource.LEVER: LeverBoardsFetcher(http, lever_companies),
    }
