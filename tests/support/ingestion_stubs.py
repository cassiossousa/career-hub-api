"""Shared fetcher/item stubs for ingestion service tests (domain-only)."""

from __future__ import annotations

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource


class StubFetcher:
    """JobFetcher stand-in returning canned items or raising an error."""

    def __init__(
        self,
        source: JobSource,
        items: tuple[IngestedJob, ...] = (),
        error: Exception | None = None,
        full_enumeration: bool = False,
    ) -> None:
        self._source = source
        self.items = items
        self.error = error
        self._full_enumeration = full_enumeration

    @property
    def source(self) -> JobSource:
        return self._source

    @property
    def full_enumeration(self) -> bool:
        return self._full_enumeration

    def fetch(self) -> tuple[IngestedJob, ...]:
        if self.error is not None:
            raise self.error
        return self.items


def ingested_item(
    url: str = "https://remoteok.com/j/1",
    *,
    external_id: str | None = "ext-1",
    title: str = "Backend Dev",
    level: JobLevel | None = None,
    area: JobArea | None = None,
    salary_min: int | None = None,
    salary_max: int | None = None,
) -> IngestedJob:
    return IngestedJob(
        url=url,
        title=title,
        company="Acme",
        location="Remote",
        external_id=external_id,
        remote=True,
        level=level,
        area=area,
        salary_min=salary_min,
        salary_max=salary_max,
    )
