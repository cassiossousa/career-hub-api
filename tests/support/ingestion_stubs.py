"""Shared fetcher/item stubs for ingestion service tests (domain-only)."""

from __future__ import annotations

from typing import TypedDict, Unpack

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


class ItemOverrides(TypedDict, total=False):
    external_id: str | None
    title: str
    level: JobLevel | None
    area: JobArea | None
    salary_min: int | None
    salary_max: int | None


def ingested_item(
    url: str = "https://remoteok.com/j/1",
    **overrides: Unpack[ItemOverrides],
) -> IngestedJob:
    return IngestedJob(
        url=url,
        title=overrides.get("title", "Backend Dev"),
        company="Acme",
        location="Remote",
        external_id=overrides.get("external_id", "ext-1"),
        remote=True,
        level=overrides.get("level"),
        area=overrides.get("area"),
        salary_min=overrides.get("salary_min"),
        salary_max=overrides.get("salary_max"),
    )
