"""Source fetchers: HTTP + parsing -> IngestedJob tuples.

Implemented for real: RemoteOK + WeWorkRemotely + Remotive
(``JobSource.REMOTE``),
Sólides (official public MCP server), Empregos.com.br (public search
API), Cate SP (Prefeitura de São Paulo vacancies board, backing
``JobSource.CASA_DO_TRABALHADOR``), and Gupy (public job portal). The
Brazilian sources live in ``ingestion_fetchers_br`` (Sólides MCP in
``ingestion_fetchers_solides``). Greenhouse/Lever/Ashby
boards are config-gated (``ingestion_fetchers_boards``). Google Jobs
uses the SerpApi ``google_jobs`` engine and needs
``INGESTION_GOOGLE_JOBS_API_KEY`` + ``INGESTION_GOOGLE_JOBS_QUERY``
(``ingestion_fetchers_google``). The five zero-config sources above are
opt-in via ``INGESTION_SOURCES`` (default: ``solides`` only); config-gated
sources stay registered so empty config still records an honest failed
run. SINE Bahia and ``other`` have no
public feed — they return ``IngestionUnsupportedError`` so runs are
recorded honestly as failed instead of fabricating data. See
``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionUnsupportedError,
    JobFetcher,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion_fetchers_boards import board_fetchers
from job_tracker_api.infrastructure.ingestion_fetchers_br import (
    CateFetcher,
    EmpregosComBrFetcher,
    GupyFetcher,
)
from job_tracker_api.infrastructure.ingestion_fetchers_google import (
    GoogleJobsConfig,
    GoogleJobsFetcher,
)
from job_tracker_api.infrastructure.ingestion_fetchers_solides import SolidesFetcher
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.ingestion_parsers_remoteok import (
    REMOTEOK_API_URL,
    parse_remoteok,
)
from job_tracker_api.infrastructure.ingestion_parsers_remotive import (
    REMOTIVE_API_URL,
    parse_remotive,
)
from job_tracker_api.infrastructure.ingestion_parsers_weworkremotely import (
    WEWORKREMOTELY_PROGRAMMING_RSS,
    parse_weworkremotely,
)


class RemoteBoardsFetcher:
    """Aggregates RemoteOK + WeWorkRemotely + Remotive under ``JobSource.REMOTE``.

    Strict: if any feed fails the whole fetch fails. A partial remote
    listing cannot prove a posting closed, so ``full_enumeration`` must
    never be claimed on incomplete data.
    """

    source = JobSource.REMOTE
    full_enumeration = True

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        items = list(parse_remoteok(self._http.get_json(REMOTEOK_API_URL)))
        items.extend(parse_weworkremotely(self._http.get_text(WEWORKREMOTELY_PROGRAMMING_RSS)))
        items.extend(parse_remotive(self._http.get_json(REMOTIVE_API_URL)))
        return tuple(items)


class UnsupportedFetcher:
    """Fetcher for sources without a deterministic public feed."""

    def __init__(self, source: JobSource, reason: str) -> None:
        self._source = source
        self._reason = reason

    @property
    def source(self) -> JobSource:
        return self._source

    @property
    def full_enumeration(self) -> bool:
        return False

    def fetch(self) -> tuple[IngestedJob, ...]:
        raise IngestionUnsupportedError(f"{self._source.value}: {self._reason}")


class EmptyFetcher:
    """Fetcher for ``manual`` — nothing to scrape, always succeeds empty."""

    source = JobSource.MANUAL
    full_enumeration = False

    def fetch(self) -> tuple[IngestedJob, ...]:
        return ()


_UNSUPPORTED_REASONS = {
    JobSource.SINE_BAHIA: "candidate-login-gated portal; no public feed",
    JobSource.OTHER: "catch-all source is not ingestible",
}

_LIVE_FETCH_SOURCES = (
    JobSource.REMOTE,
    JobSource.SOLIDES,
    JobSource.EMPREGOS_COM_BR,
    JobSource.CASA_DO_TRABALHADOR,
    JobSource.GREENHOUSE,
    JobSource.LEVER,
    JobSource.ASHBY,
    JobSource.GUPY,
    JobSource.GOOGLE_JOBS,
)

# Sources that scrape with zero extra configuration; each must be opted
# in via ``INGESTION_SOURCES`` or it never registers a fetcher.
_ZERO_CONFIG_SOURCES = frozenset(
    {
        JobSource.REMOTE,
        JobSource.SOLIDES,
        JobSource.EMPREGOS_COM_BR,
        JobSource.CASA_DO_TRABALHADOR,
        JobSource.GUPY,
    }
)


@dataclass(frozen=True, slots=True)
class FetcherTuning:
    """Optional per-source fetcher configuration; empty means defaults."""

    greenhouse_boards: tuple[str, ...] = ()
    lever_companies: tuple[str, ...] = ()
    ashby_orgs: tuple[str, ...] = ()
    google_jobs_api_key: str = ""
    google_jobs_query: str = ""
    google_jobs_location: str = ""
    google_jobs_gl: str = "br"
    google_jobs_match_query: str = ""
    empregos_keywords: tuple[str, ...] = ()
    solides_profile_context: str = ""
    solides_search_queries: tuple[str, ...] = ()


def _configured_fetchers(
    http: PoliteHttpClient, tuning: FetcherTuning
) -> dict[JobSource, JobFetcher]:
    return {
        JobSource.REMOTE: RemoteBoardsFetcher(http),
        JobSource.SOLIDES: SolidesFetcher(
            http,
            profile_context=tuning.solides_profile_context,
            search_queries=tuning.solides_search_queries,
        ),
        JobSource.EMPREGOS_COM_BR: EmpregosComBrFetcher(http, keywords=tuning.empregos_keywords),
        JobSource.CASA_DO_TRABALHADOR: CateFetcher(http),
        JobSource.GUPY: GupyFetcher(http),
        JobSource.GOOGLE_JOBS: GoogleJobsFetcher(
            http,
            config=GoogleJobsConfig(
                api_key=tuning.google_jobs_api_key,
                query=tuning.google_jobs_query,
                location=tuning.google_jobs_location,
                gl=tuning.google_jobs_gl,
                match_query=tuning.google_jobs_match_query,
            ),
        ),
        JobSource.MANUAL: EmptyFetcher(),
    }


def _gate_zero_config(
    fetchers: dict[JobSource, JobFetcher], sources: frozenset[JobSource] | None
) -> dict[JobSource, JobFetcher]:
    """Drop zero-config fetchers whose source is not opted in."""
    if sources is None:
        return fetchers
    return {
        source: fetcher
        for source, fetcher in fetchers.items()
        if source not in _ZERO_CONFIG_SOURCES or source in sources
    }


def build_fetchers(
    http: PoliteHttpClient,
    *,
    live: bool = True,
    tuning: FetcherTuning | None = None,
    sources: frozenset[JobSource] | None = None,
) -> dict[JobSource, JobFetcher]:
    """Registry of fetchers keyed by JobSource.

    ``live=False`` swaps every network-backed fetcher for an
    ``UnsupportedFetcher`` so callers like the API fuzz harness get fast,
    honest failed runs instead of unbounded third-party scraping. Board
    fetchers activate only when their config lists are non-empty.
    ``sources`` opts zero-config sources in (``None`` keeps all of them,
    for tests and tooling); gated-out sources get no fetcher, so
    ``run_all`` skips them without recording failed runs.
    """
    resolved = tuning or FetcherTuning()
    fetchers = _gate_zero_config(_configured_fetchers(http, resolved), sources)
    fetchers.update(
        board_fetchers(
            http,
            greenhouse_boards=resolved.greenhouse_boards,
            lever_companies=resolved.lever_companies,
            ashby_orgs=resolved.ashby_orgs,
        )
    )
    for source, reason in _UNSUPPORTED_REASONS.items():
        fetchers[source] = UnsupportedFetcher(source, reason)
    if not live:
        for source in _LIVE_FETCH_SOURCES:
            if source in fetchers:
                fetchers[source] = UnsupportedFetcher(source, "live fetching disabled")
    return fetchers
