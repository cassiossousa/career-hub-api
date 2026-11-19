"""Service construction helpers: wire repositories into services per request."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
    SqlAlchemyResumeRepository,
)
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.resumes import ResumeService


def _portfolio_repo(session: Session) -> PortfolioRepository:
    return SqlAlchemyPortfolioRepository(session)


def _application_repo(session: Session) -> ApplicationRepository:
    return SqlAlchemyApplicationRepository(session)


def _resume_repo(session: Session) -> ResumeRepository:
    return SqlAlchemyResumeRepository(session)


def build_job_service(session: Session) -> JobService:
    return JobService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
    )


def build_application_service(session: Session) -> ApplicationService:
    return ApplicationService(
        _application_repo(session),
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _resume_repo(session),
    )


def build_portfolio_service(session: Session) -> PortfolioService:
    return PortfolioService(_portfolio_repo(session))


def build_resume_service(session: Session) -> ResumeService:
    return ResumeService(
        _resume_repo(session),
        _application_repo(session),
    )


def build_match_service(session: Session) -> MatchService:
    return MatchService(
        SqlAlchemyJobRepository(session),
        _portfolio_repo(session),
        _resume_repo(session),
        _application_repo(session),
    )
