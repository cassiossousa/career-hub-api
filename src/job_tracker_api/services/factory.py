"""Service construction helpers: wire repositories into services per request."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
)
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.portfolio import PortfolioService


def _portfolio_repo(session: Session) -> PortfolioRepository:
    return SqlAlchemyPortfolioRepository(session)


def build_job_service(session: Session) -> JobService:
    return JobService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
    )


def build_application_service(session: Session) -> ApplicationService:
    return ApplicationService(
        SqlAlchemyApplicationRepository(session),
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
    )


def build_portfolio_service(session: Session) -> PortfolioService:
    return PortfolioService(_portfolio_repo(session))
