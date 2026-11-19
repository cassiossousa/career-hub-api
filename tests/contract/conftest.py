"""Shared contract fixtures: TestClient backed by in-memory fake repositories."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.api.dependencies import (
    get_application_service,
    get_job_service,
    get_match_service,
    get_portfolio_service,
    get_resume_service,
)
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.resumes import ResumeService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    portfolio,
)

JOB_PAYLOAD = {
    "source": "manual",
    "url": "https://example.com/jobs/1",
    "title": "Backend Dev",
    "company": "Acme",
    "location": "Salvador",
    "area": "backend",
    "level": "junior",
}

PORTFOLIO_PAYLOAD = {
    "locale": "en",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "username": "cassi",
        "location": "Brazil",
    },
}


@pytest.fixture
def api_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)
    jobs = FakeJobRepository([job(1)])
    apps = FakeApplicationRepository()
    portfolio_repo = FakePortfolioRepository(portfolio())
    resumes = FakeResumeRepository()
    app.dependency_overrides[get_job_service] = lambda: JobService(jobs, portfolio_repo)
    app.dependency_overrides[get_application_service] = lambda: ApplicationService(
        apps, jobs, portfolio_repo, resumes
    )
    app.dependency_overrides[get_portfolio_service] = lambda: PortfolioService(portfolio_repo)
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(resumes, apps)
    app.dependency_overrides[get_match_service] = lambda: MatchService(
        jobs, portfolio_repo, resumes, apps
    )
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
