"""In-memory IngestionService wiring for ingestion service tests."""

from __future__ import annotations

from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.domain.requirement_extract import RequirementExtractor
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from tests.support.fakes import (
    FakeIngestionRunRepository,
    FakeJobRepository,
    FakePortfolioRepository,
)
from tests.support.fakes.builders import portfolio
from tests.support.ingestion_stubs import StubFetcher


def build_ingestion_service(
    fetchers: dict[JobSource, StubFetcher],
    jobs: FakeJobRepository | None = None,
    filters: PortfolioFilters | None = None,
    requirement_extractor: RequirementExtractor | None = None,
) -> tuple[IngestionService, FakeIngestionRunRepository, FakeJobRepository]:
    job_repo = jobs or FakeJobRepository()
    runs = FakeIngestionRunRepository()
    portfolio_repo = FakePortfolioRepository(portfolio(filters=filters))
    service = IngestionService(
        IngestionDeps(
            jobs=job_repo,
            runs=runs,
            portfolio=portfolio_repo,
            fetchers=fetchers,
            requirement_extractor=requirement_extractor,
        )
    )
    return service, runs, job_repo
