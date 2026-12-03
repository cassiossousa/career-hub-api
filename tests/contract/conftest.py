"""Shared contract fixtures: TestClient backed by in-memory fake repositories."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.application import create_app
from job_tracker_api.api.dependencies import (
    get_application_service,
    get_apply_fill_service,
    get_apply_run_service,
    get_contact_service,
    get_cover_letter_service,
    get_export_service,
    get_filter_preset_service,
    get_ingestion_service,
    get_interview_service,
    get_job_service,
    get_match_service,
    get_offer_service,
    get_portfolio_service,
    get_profile_fact_service,
    get_resume_service,
    get_resume_tailoring_service,
    get_skill_service,
)
from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.config import Settings
from job_tracker_api.services.applications import ApplicationService, ApplicationServiceDeps
from job_tracker_api.services.apply_fill import ApplyFillDeps, ApplyFillService
from job_tracker_api.services.apply_runs import ApplyRunService, ApplyRunServiceDeps
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.ingestion import IngestionDeps, IngestionService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resume_tailoring import ResumeTailoringDeps, ResumeTailoringService
from job_tracker_api.services.resumes import ResumeService
from job_tracker_api.services.skills import SkillService
from tests.support.fakes import (
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeApplyRunRepository,
    FakeContactRepository,
    FakeCoverLetterRepository,
    FakeFilterPresetRepository,
    FakeIngestionRunRepository,
    FakeInterviewRepository,
    FakeJobRepository,
    FakeOfferRepository,
    FakePortfolioRepository,
    FakeProfileFactRepository,
    FakeResumeRepository,
    FakeSkillRepository,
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


def create_application(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    """Create a job + saved application; returns the application payload."""
    job = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers).json()
    response = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    app: dict[str, object] = response.json()
    return app


def enqueue_apply(client: TestClient, headers: dict[str, str], app_id: object) -> dict[str, object]:
    """Enqueue an apply run for an application; returns the run payload."""
    response = client.post(f"/api/applications/{app_id}/apply", headers=headers)
    assert response.status_code == 201, response.text
    run: dict[str, object] = response.json()
    return run


PORTFOLIO_PAYLOAD = {
    "locale": "en",
    "basics": {
        "fullName": "Cassio",
        "headline": "Backend developer",
        "subtitle": "Builds APIs",
        "location": "Brazil",
    },
}

SKILLS_RESUME_PAYLOAD = {
    "locale": "en",
    "summary": "Tailored resume",
    "basics": PORTFOLIO_PAYLOAD["basics"],
    "experience": [
        {
            "company": "Acme",
            "role": "Engineer",
            "start": "2023-01",
            "bullets": [
                {"text": "Built the dashboard", "skills": ["React", "Figma"]},
                {"text": "Modeled data", "skills": ["Postgres"]},
            ],
        }
    ],
    "projects": [
        {
            "slug": "api",
            "title": "API Service",
            "summary": "REST API",
            "technologies": ["FastAPI"],
        }
    ],
}


def create_skill(
    client: TestClient, headers: dict[str, str], name: str, group: str
) -> dict[str, object]:
    response = client.post("/api/skills", json={"name": name, "group": group}, headers=headers)
    assert response.status_code == 201, response.text
    skill: dict[str, object] = response.json()
    return skill


def seed_resume(client: TestClient, headers: dict[str, str]) -> int:
    job = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers).json()
    app = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers).json()
    response = client.put(
        f"/api/applications/{app['id']}/resume", json=SKILLS_RESUME_PAYLOAD, headers=headers
    )
    assert response.status_code == 200, response.text
    app_id: int = app["id"]
    return app_id


class StubFetcher:
    """Test fetcher returning canned IngestedJob items (no network)."""

    def __init__(self, source: JobSource, items: tuple[IngestedJob, ...]) -> None:
        self._source = source
        self._items = items

    @property
    def source(self) -> JobSource:
        return self._source

    @property
    def full_enumeration(self) -> bool:
        return False

    def fetch(self) -> tuple[IngestedJob, ...]:
        return self._items


STUB_INGESTED_JOB = IngestedJob(
    url="https://remoteok.com/remote-jobs/1",
    title="Remote Backend Dev",
    company="Acme",
    location="Remote",
    external_id="remoteok-1",
    remote=True,
)


@dataclass
class ContractFakes:
    jobs: FakeJobRepository
    apps: FakeApplicationRepository
    portfolio: FakePortfolioRepository
    resumes: FakeResumeRepository
    events: FakeApplicationEventRepository
    interviews: FakeInterviewRepository
    contacts: FakeContactRepository
    offers: FakeOfferRepository
    cover_letters: FakeCoverLetterRepository
    skills: FakeSkillRepository
    presets: FakeFilterPresetRepository
    facts: FakeProfileFactRepository
    apply_runs: FakeApplyRunRepository
    ingestion_runs: FakeIngestionRunRepository


def _fakes() -> ContractFakes:
    return ContractFakes(
        jobs=FakeJobRepository([job(1)]),
        apps=FakeApplicationRepository(),
        portfolio=FakePortfolioRepository(portfolio()),
        resumes=FakeResumeRepository(),
        events=FakeApplicationEventRepository(),
        interviews=FakeInterviewRepository(),
        contacts=FakeContactRepository(),
        offers=FakeOfferRepository(),
        cover_letters=FakeCoverLetterRepository(),
        skills=FakeSkillRepository(),
        presets=FakeFilterPresetRepository(),
        facts=FakeProfileFactRepository(),
        apply_runs=FakeApplyRunRepository(),
        ingestion_runs=FakeIngestionRunRepository(),
    )


def _wire_core_services(app: FastAPI, f: ContractFakes) -> None:
    app.dependency_overrides[get_job_service] = lambda: JobService(f.jobs, f.portfolio, f.apps)
    app.dependency_overrides[get_application_service] = lambda: ApplicationService(
        ApplicationServiceDeps(
            applications=f.apps,
            jobs=f.jobs,
            portfolio=f.portfolio,
            resumes=f.resumes,
            events=f.events,
        )
    )
    app.dependency_overrides[get_portfolio_service] = lambda: PortfolioService(f.portfolio)
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(f.resumes, f.apps)
    match_service = MatchService(f.jobs, f.portfolio, f.resumes, f.apps)
    app.dependency_overrides[get_match_service] = lambda: match_service
    app.dependency_overrides[get_resume_tailoring_service] = lambda: ResumeTailoringService(
        ResumeTailoringDeps(
            match=match_service,
            resumes=f.resumes,
            applications=f.apps,
            jobs=f.jobs,
            events=f.events,
        )
    )
    app.dependency_overrides[get_interview_service] = lambda: InterviewService(
        f.interviews, f.apps, f.jobs
    )
    app.dependency_overrides[get_contact_service] = lambda: ContactService(
        f.contacts, f.contacts, f.apps
    )
    app.dependency_overrides[get_offer_service] = lambda: OfferService(f.offers, f.apps)
    app.dependency_overrides[get_cover_letter_service] = lambda: CoverLetterService(
        f.cover_letters, f.apps
    )
    app.dependency_overrides[get_skill_service] = lambda: SkillService(f.skills, f.resumes)
    app.dependency_overrides[get_filter_preset_service] = lambda: FilterPresetService(f.presets)
    app.dependency_overrides[get_export_service] = lambda: ExportService(f.apps, f.jobs)
    app.dependency_overrides[get_profile_fact_service] = lambda: ProfileFactService(f.facts)


def _wire_apply_services(app: FastAPI, f: ContractFakes) -> None:
    app.dependency_overrides[get_apply_run_service] = lambda: ApplyRunService(
        ApplyRunServiceDeps(
            runs=f.apply_runs,
            applications=f.apps,
            jobs=f.jobs,
            resumes=f.resumes,
            events=f.events,
            facts=f.facts,
        )
    )
    app.dependency_overrides[get_apply_fill_service] = lambda: ApplyFillService(
        ApplyFillDeps(
            runs=f.apply_runs,
            jobs=f.jobs,
            facts=f.facts,
            resumes=f.resumes,
            portfolio=f.portfolio,
            events=f.events,
        )
    )
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        IngestionDeps(
            jobs=f.jobs,
            runs=f.ingestion_runs,
            portfolio=f.portfolio,
            fetchers={JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (STUB_INGESTED_JOB,))},
        )
    )


@pytest.fixture
def api_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)
    fakes = _fakes()
    _wire_core_services(app, fakes)
    _wire_apply_services(app, fakes)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
