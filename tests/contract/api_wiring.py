"""Contract-test wiring: in-memory fakes bound into the FastAPI app.

Split from ``conftest.py`` to keep the fixture module under the
module-length cap. ``api_client`` calls :func:`wire_contract_services`.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import FastAPI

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
    get_salary_benchmark_service,
    get_skill_service,
    get_touchpoint_service,
)
from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.infrastructure.derived_content import (
    DerivedPortfolioRepository,
    DerivedResumeRepository,
)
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
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from job_tracker_api.services.skills import SkillService
from job_tracker_api.services.touchpoints import TouchpointService
from tests.support.fakes import (
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeApplyRunRepository,
    FakeContactRepository,
    FakeCoverLetterRepository,
    FakeFilterPresetRepository,
    FakeIngestionRunRepository,
    FakeInterviewRepository,
    FakeJobNoteRepository,
    FakeJobRepository,
    FakeOfferRepository,
    FakePortfolioRepository,
    FakeProfileFactRepository,
    FakeResumeRepository,
    FakeSkillRepository,
    FakeTouchpointRepository,
    job,
    portfolio,
)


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
    job_notes: FakeJobNoteRepository
    apps: FakeApplicationRepository
    portfolio: FakePortfolioRepository
    resumes: FakeResumeRepository
    events: FakeApplicationEventRepository
    interviews: FakeInterviewRepository
    touchpoints: FakeTouchpointRepository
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
        job_notes=FakeJobNoteRepository(),
        apps=FakeApplicationRepository(),
        portfolio=FakePortfolioRepository(portfolio()),
        resumes=FakeResumeRepository(),
        events=FakeApplicationEventRepository(),
        interviews=FakeInterviewRepository(),
        touchpoints=FakeTouchpointRepository(),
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
    # Mirror production wiring: resume/portfolio reads derive skill_groups
    # from resume text against the skill catalog.
    portfolio_repo = DerivedPortfolioRepository(f.portfolio, f.skills)
    resume_repo = DerivedResumeRepository(f.resumes, f.skills)
    app.dependency_overrides[get_job_service] = lambda: JobService(
        f.jobs, portfolio_repo, f.apps, f.job_notes
    )
    app.dependency_overrides[get_application_service] = lambda: ApplicationService(
        ApplicationServiceDeps(
            applications=f.apps,
            jobs=f.jobs,
            portfolio=portfolio_repo,
            resumes=resume_repo,
            events=f.events,
        )
    )
    app.dependency_overrides[get_portfolio_service] = lambda: PortfolioService(portfolio_repo)
    app.dependency_overrides[get_resume_service] = lambda: ResumeService(resume_repo, f.apps)
    match_service = MatchService(f.jobs, portfolio_repo, resume_repo, f.apps)
    app.dependency_overrides[get_match_service] = lambda: match_service
    app.dependency_overrides[get_resume_tailoring_service] = lambda: ResumeTailoringService(
        ResumeTailoringDeps(
            match=match_service,
            resumes=resume_repo,
            applications=f.apps,
            jobs=f.jobs,
            events=f.events,
        )
    )
    app.dependency_overrides[get_interview_service] = lambda: InterviewService(
        f.interviews, f.apps, f.jobs
    )
    app.dependency_overrides[get_touchpoint_service] = lambda: TouchpointService(
        f.touchpoints, f.contacts, f.apps, resume_repo
    )
    app.dependency_overrides[get_contact_service] = lambda: ContactService(
        f.contacts, f.contacts, f.apps
    )
    app.dependency_overrides[get_offer_service] = lambda: OfferService(f.offers, f.apps)
    app.dependency_overrides[get_cover_letter_service] = lambda: CoverLetterService(
        f.cover_letters, f.apps
    )
    app.dependency_overrides[get_skill_service] = lambda: SkillService(f.skills, resume_repo)
    app.dependency_overrides[get_filter_preset_service] = lambda: FilterPresetService(f.presets)
    app.dependency_overrides[get_export_service] = lambda: ExportService(f.apps, f.jobs)
    app.dependency_overrides[get_profile_fact_service] = lambda: ProfileFactService(f.facts)


def _wire_apply_services(app: FastAPI, f: ContractFakes) -> None:
    portfolio_repo = DerivedPortfolioRepository(f.portfolio, f.skills)
    resume_repo = DerivedResumeRepository(f.resumes, f.skills)
    salary = SalaryBenchmarkService(f.jobs, f.apps)
    app.dependency_overrides[get_salary_benchmark_service] = lambda: salary
    app.dependency_overrides[get_apply_run_service] = lambda: ApplyRunService(
        ApplyRunServiceDeps(
            runs=f.apply_runs,
            applications=f.apps,
            jobs=f.jobs,
            resumes=resume_repo,
            events=f.events,
            facts=f.facts,
        )
    )
    app.dependency_overrides[get_apply_fill_service] = lambda: ApplyFillService(
        ApplyFillDeps(
            runs=f.apply_runs,
            jobs=f.jobs,
            facts=f.facts,
            resumes=resume_repo,
            portfolio=portfolio_repo,
            events=f.events,
            salary=salary,
        )
    )
    app.dependency_overrides[get_ingestion_service] = lambda: IngestionService(
        IngestionDeps(
            jobs=f.jobs,
            runs=f.ingestion_runs,
            portfolio=portfolio_repo,
            fetchers={JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (STUB_INGESTED_JOB,))},
        )
    )


def wire_contract_services(app: FastAPI) -> ContractFakes:
    """Bind every service dependency override to fresh in-memory fakes."""
    fakes = _fakes()
    _wire_core_services(app, fakes)
    _wire_apply_services(app, fakes)
    return fakes
