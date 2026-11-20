"""Source fetchers: HTTP + parsing -> IngestedJob tuples.

Only sources with a deterministic public feed are implemented for real:
RemoteOK (JSON API) and WeWorkRemotely (RSS), both surfaced under
``JobSource.REMOTE``. Brazilian boards (Gupy, Sólides, Empregos.com.br,
SINE Bahia, Casa do Trabalhador) and Google Jobs have no stable public
machine-readable feed — they return ``IngestionUnsupportedError`` so runs
are recorded honestly as failed instead of fabricating data. See
``docs/adr/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from job_tracker_api.domain.ingestion import (
    IngestedJob,
    IngestionUnsupportedError,
    JobFetcher,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.ingestion.http import (
    FetchError,
    PoliteHttpClient,
)
from job_tracker_api.infrastructure.ingestion.parsers import (
    REMOTEOK_API_URL,
    WEWORKREMOTELY_PROGRAMMING_RSS,
    parse_remoteok,
    parse_weworkremotely,
)


class RemoteBoardsFetcher:
    """Aggregates RemoteOK + WeWorkRemotely under ``JobSource.REMOTE``."""

    source = JobSource.REMOTE

    def __init__(self, http: PoliteHttpClient) -> None:
        self._http = http

    def fetch(self) -> tuple[IngestedJob, ...]:
        items: list[IngestedJob] = []
        errors: list[str] = []
        try:
            items.extend(parse_remoteok(self._http.get_json(REMOTEOK_API_URL)))
        except (FetchError, ValueError) as exc:
            errors.append(f"remoteok: {exc}")
        try:
            items.extend(parse_weworkremotely(self._http.get_text(WEWORKREMOTELY_PROGRAMMING_RSS)))
        except (FetchError, ValueError) as exc:
            errors.append(f"weworkremotely: {exc}")
        if errors and not items:
            raise FetchError("; ".join(errors)) from None
        return tuple(items)


class UnsupportedFetcher:
    """Fetcher for sources without a deterministic public feed."""

    def __init__(self, source: JobSource, reason: str) -> None:
        self._source = source
        self._reason = reason

    @property
    def source(self) -> JobSource:
        return self._source

    def fetch(self) -> tuple[IngestedJob, ...]:
        raise IngestionUnsupportedError(f"{self._source.value}: {self._reason}")


class EmptyFetcher:
    """Fetcher for ``manual`` — nothing to scrape, always succeeds empty."""

    source = JobSource.MANUAL

    def fetch(self) -> tuple[IngestedJob, ...]:
        return ()


_UNSUPPORTED_REASONS = {
    JobSource.GUPY: "no public machine-readable feed (per-company Gupy boards)",
    JobSource.SOLIDES: "no public machine-readable feed (per-company Sólides boards)",
    JobSource.EMPREGOS_COM_BR: "JS-rendered search pages; no stable public feed",
    JobSource.SINE_BAHIA: "no documented public API; HTML structure unstable",
    JobSource.CASA_DO_TRABALHADOR: "SINE portal has no public machine-readable feed",
    JobSource.GOOGLE_JOBS: "requires a configured Google Cloud API key (not enabled)",
    JobSource.OTHER: "catch-all source is not ingestible",
}


def build_fetchers(http: PoliteHttpClient) -> dict[JobSource, JobFetcher]:
    """Registry of fetchers keyed by JobSource."""
    fetchers: dict[JobSource, JobFetcher] = {
        JobSource.REMOTE: RemoteBoardsFetcher(http),
        JobSource.MANUAL: EmptyFetcher(),
    }
    for source, reason in _UNSUPPORTED_REASONS.items():
        fetchers[source] = UnsupportedFetcher(source, reason)
    return fetchers
