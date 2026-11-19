"""Service tests with in-memory fake repositories (state assertions)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.applications import (
    Application,
    ApplicationDraft,
    ApplicationFilter,
    ApplicationNotFoundError,
    ApplicationPatch,
    ApplicationStatus,
)
from job_tracker_api.domain.jobs import (
    Job,
    JobArea,
    JobDraft,
    JobFilter,
    JobFilterResult,
    JobLevel,
    JobPatch,
    JobSource,
    JobStats,
)
from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioBasics,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    JobNotFoundError,
    LocalizedText,
    PortfolioId,
    PortfolioNotFoundError,
)
from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.portfolio import PortfolioService

NOW = datetime(2025, 6, 1, 12, 0, 0, tzinfo=UTC)


def _localized(text: str = "Hello") -> LocalizedText:
    return LocalizedText(translations={"en": text})


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Cassio",
        headline=_localized("Dev"),
        subtitle=_localized("Sub"),
        username="cassi",
        location=_localized("BR"),
    )


def _portfolio(filters: PortfolioFilters | None = None) -> Portfolio:
    return Portfolio(
        id=PortfolioId(1),
        basics=_basics(),
        experience=(),
        skill_groups=(),
        projects=(),
        filters=filters or PortfolioFilters(),
        created_at=NOW,
        updated_at=NOW,
    )


def _job_base(job_id: int = 1) -> Job:
    return Job(
        id=JobId(job_id),
        source=JobSource.MANUAL,
        url=f"https://example.com/j{job_id}",
        title=f"Job {job_id}",
        company="Acme",
        location="Salvador",
        area=JobArea.BACKEND,
        level=JobLevel.JUNIOR,
        external_id=None,
        contract_type=None,
        description="",
        remote=False,
        salary_min=None,
        salary_max=None,
        currency="BRL",
        posted_at=NOW,
        last_seen_at=None,
        match_score=None,
        requirements=(),
        filter_result=JobFilterResult.UNEVALUATED,
        created_at=NOW,
    )


def _draft_base() -> JobDraft:
    return JobDraft(
        source=JobSource.MANUAL,
        url="https://example.com/new",
        title="New Job",
        company="Acme",
        location="Salvador",
        area=JobArea.BACKEND,
        level=JobLevel.JUNIOR,
    )


class FakeJobRepository:
    """In-memory JobRepository; records list_filtered calls for assertions."""

    def __init__(self, jobs: list[Job] | None = None) -> None:
        self.jobs = list(jobs or [])
        self.list_calls: list[JobFilter] = []
        self._next_id = 100

    def list_filtered(
        self, *, filters: JobFilter, limit: int, offset: int
    ) -> tuple[list[Job], int]:
        self.list_calls.append(filters)
        return self.jobs[offset : offset + limit], len(self.jobs)

    def get(self, job_id: JobId) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    def add(self, draft: JobDraft) -> Job:
        self._next_id += 1
        job = replace(
            _job_base(self._next_id),
            source=draft.source,
            url=draft.url,
            title=draft.title,
            company=draft.company,
            location=draft.location,
            area=draft.area,
            level=draft.level,
            external_id=draft.external_id,
            contract_type=draft.contract_type,
            description=draft.description,
            remote=draft.remote,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            currency=draft.currency,
            posted_at=draft.posted_at,
            match_score=draft.match_score,
            requirements=draft.requirements,
            filter_result=draft.filter_result,
        )
        self.jobs.append(job)
        return job

    def update(self, job_id: JobId, patch: JobPatch) -> Job | None:
        job = self.get(job_id)
        if job is None:
            return None
        updated = Job(
            id=job.id,
            source=job.source,
            url=job.url,
            title=patch.title if patch.title is not None else job.title,
            company=patch.company if patch.company is not None else job.company,
            location=patch.location if patch.location is not None else job.location,
            area=patch.area if patch.area is not None else job.area,
            level=patch.level if patch.level is not None else job.level,
            external_id=job.external_id,
            contract_type=(
                patch.contract_type if patch.contract_type is not None else job.contract_type
            ),
            description=patch.description if patch.description is not None else job.description,
            remote=patch.remote if patch.remote is not None else job.remote,
            salary_min=patch.salary_min if patch.salary_min is not None else job.salary_min,
            salary_max=patch.salary_max if patch.salary_max is not None else job.salary_max,
            currency=patch.currency if patch.currency is not None else job.currency,
            posted_at=patch.posted_at if patch.posted_at is not None else job.posted_at,
            last_seen_at=job.last_seen_at,
            match_score=patch.match_score if patch.match_score is not None else job.match_score,
            requirements=(
                patch.requirements if patch.requirements is not None else job.requirements
            ),
            filter_result=(
                patch.filter_result if patch.filter_result is not None else job.filter_result
            ),
            created_at=job.created_at,
        )
        self.jobs = [updated if j.id == job_id else j for j in self.jobs]
        return updated

    def find_by_dedup(self, *, source: JobSource, external_id: str | None, url: str) -> Job | None:
        for j in self.jobs:
            if j.url == url or (
                external_id is not None and j.source == source and j.external_id == external_id
            ):
                return j
        return None

    def stats(self) -> JobStats:
        return JobStats(
            total=len(self.jobs),
            by_source={},
            by_level={},
            by_area={},
            filtered={},
            applications_by_status={},
            avg_match_score=None,
            jobs_by_age={},
        )


class FakeApplicationRepository:
    def __init__(self) -> None:
        self.apps: list[Application] = []
        self._next_id = 1

    def list_by(
        self,
        *,
        status: ApplicationStatus | None,
        job_id: JobId | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Application], int]:
        return self.apps[offset : offset + limit], len(self.apps)

    def get(self, application_id: ApplicationId) -> Application | None:
        return next((a for a in self.apps if a.id == application_id), None)

    def get_by_job(self, job_id: JobId) -> Application | None:
        return next((a for a in self.apps if a.job_id == job_id), None)

    def add(self, draft: ApplicationDraft, portfolio_id: PortfolioId) -> Application:
        if self.get_by_job(draft.job_id) is not None:
            raise DuplicateJobError("job already has an application")
        self._next_id += 1
        app = Application(
            id=ApplicationId(self._next_id),
            job_id=draft.job_id,
            portfolio_id=portfolio_id,
            status=draft.status,
            notes=draft.notes,
            applied_at=draft.applied_at,
            status_changed_at=NOW,
            created_at=NOW,
        )
        self.apps.append(app)
        return app

    def update(self, application_id: ApplicationId, patch: ApplicationPatch) -> Application | None:
        app = self.get(application_id)
        if app is None:
            return None
        updated = replace(
            app,
            status=patch.status if patch.status is not None else app.status,
            notes=app.notes if patch.notes is None else patch.notes,
            applied_at=(app.applied_at if patch.applied_at is None else patch.applied_at),
        )
        self.apps = [updated if a.id == application_id else a for a in self.apps]
        return updated


class FakePortfolioRepository:
    def __init__(self, portfolio: Portfolio | None = None) -> None:
        self._portfolio = portfolio
        self.upserts: list[PortfolioContent] = []

    def get(self) -> Portfolio | None:
        return self._portfolio

    def upsert(self, content: PortfolioContent) -> Portfolio:
        self.upserts.append(content)
        self._portfolio = Portfolio(
            id=PortfolioId(1),
            basics=content.basics,
            experience=content.experience,
            skill_groups=content.skill_groups,
            projects=content.projects,
            filters=content.filters,
            created_at=NOW,
            updated_at=NOW,
        )
        return self._portfolio


class TestJobService:
    def test_list_jobs_without_preset(self) -> None:
        repo = FakeJobRepository([_job_base(1), _job_base(2)])
        service = JobService(repo, FakePortfolioRepository())
        jobs, total = service.list_jobs(filters=JobFilter(), limit=50, offset=0)
        assert total == 2
        assert len(jobs) == 2

    def test_preset_profile_merges_portfolio_filters(self) -> None:
        portfolio = _portfolio(
            PortfolioFilters(
                levels=(JobLevel.SENIOR,),
                areas=(JobArea.FRONTEND,),
                locations=("Salvador",),
                remote_only=True,
            )
        )
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository(portfolio))
        service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        merged = repo.list_calls[0]
        assert merged.levels == (JobLevel.SENIOR,)
        assert merged.areas == (JobArea.FRONTEND,)
        assert merged.locations == ("Salvador",)
        assert merged.remote_only is True

    def test_preset_does_not_override_explicit_params(self) -> None:
        portfolio = _portfolio(PortfolioFilters(levels=(JobLevel.SENIOR,)))
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository(portfolio))
        service.list_jobs(
            filters=JobFilter(level=JobLevel.JUNIOR),
            limit=50,
            offset=0,
            preset="profile",
        )
        assert repo.list_calls[0].level is JobLevel.JUNIOR
        assert repo.list_calls[0].levels == ()

    def test_preset_without_portfolio_is_noop(self) -> None:
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository(None))
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="profile")
        assert len(jobs) == 1

    def test_preset_unknown_value_ignored(self) -> None:
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository(_portfolio()))
        jobs, _ = service.list_jobs(filters=JobFilter(), limit=50, offset=0, preset="other")
        assert len(jobs) == 1
        assert repo.list_calls[0].levels == ()

    def test_get_job(self) -> None:
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository())
        assert service.get_job(JobId(1)).id == JobId(1)
        with pytest.raises(JobNotFoundError):
            service.get_job(JobId(999))

    def test_create_job_dedup_conflict(self) -> None:
        repo = FakeJobRepository([replace(_job_base(1), url="https://example.com/dup")])
        service = JobService(repo, FakePortfolioRepository())
        with pytest.raises(DuplicateJobError):
            service.create_job(replace(_draft_base(), url="https://example.com/dup"))

    def test_create_job_dedup_by_source_external_id(self) -> None:
        repo = FakeJobRepository(
            [replace(_job_base(1), source=JobSource.GUPY, external_id="g1", url="https://a")]
        )
        service = JobService(repo, FakePortfolioRepository())
        with pytest.raises(DuplicateJobError):
            service.create_job(
                replace(
                    _draft_base(), source=JobSource.GUPY, external_id="g1", url="https://different"
                )
            )
        job = service.create_job(
            replace(_draft_base(), source=JobSource.SOLIDES, external_id="g1", url="https://b")
        )
        assert job.url == "https://b"

    def test_update_job(self) -> None:
        repo = FakeJobRepository([_job_base(1)])
        service = JobService(repo, FakePortfolioRepository())
        updated = service.update_job(JobId(1), JobPatch(title="Renamed"))
        assert updated.title == "Renamed"
        with pytest.raises(JobNotFoundError):
            service.update_job(JobId(42), JobPatch(title="x"))

    def test_stats_delegates(self) -> None:
        service = JobService(FakeJobRepository([_job_base(1)]), FakePortfolioRepository())
        stats = service.stats()
        assert stats.total == 1


class TestApplicationService:
    def _setup(self, with_portfolio: bool = True) -> ApplicationService:
        jobs = FakeJobRepository([_job_base(7)])
        apps = FakeApplicationRepository()
        portfolio = FakePortfolioRepository(_portfolio() if with_portfolio else None)
        return ApplicationService(apps, jobs, portfolio)

    def test_create_requires_existing_job(self) -> None:
        service = self._setup()
        with pytest.raises(JobNotFoundError):
            service.create_application(ApplicationDraft(job_id=JobId(999)))

    def test_create_requires_portfolio(self) -> None:
        service = self._setup(with_portfolio=False)
        with pytest.raises(PortfolioNotFoundError):
            service.create_application(ApplicationDraft(job_id=JobId(7)))

    def test_create_and_duplicate(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        assert app.status is ApplicationStatus.SAVED
        assert app.portfolio_id == PortfolioId(1)
        with pytest.raises(DuplicateJobError):
            service.create_application(ApplicationDraft(job_id=JobId(7)))

    def test_get_and_update(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        assert service.get_application(app.id).job_id == JobId(7)
        updated = service.update_application(
            app.id, ApplicationPatch(status=ApplicationStatus.INTERVIEW)
        )
        assert updated.status is ApplicationStatus.INTERVIEW
        with pytest.raises(ApplicationNotFoundError):
            service.get_application(ApplicationId(999))
        with pytest.raises(ApplicationNotFoundError):
            service.update_application(ApplicationId(999), ApplicationPatch(notes="x"))

    def test_list_with_filter(self) -> None:
        service = self._setup()
        service.create_application(
            ApplicationDraft(job_id=JobId(7), status=ApplicationStatus.APPLIED)
        )
        apps, total = service.list_applications(
            filters=ApplicationFilter(status=ApplicationStatus.APPLIED),
            limit=10,
            offset=0,
        )
        assert total == 1
        assert apps[0].status is ApplicationStatus.APPLIED


class TestPortfolioService:
    def test_get_404_until_upsert(self) -> None:
        service = PortfolioService(FakePortfolioRepository(None))
        with pytest.raises(PortfolioNotFoundError):
            service.get_portfolio()

    def test_upsert_roundtrip(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        content = PortfolioContent(
            basics=_basics(),
            filters=PortfolioFilters(remote_only=True),
        )
        portfolio = service.upsert_portfolio(content)
        assert portfolio.basics.full_name == "Cassio"
        assert portfolio.filters.remote_only is True
        assert service.get_portfolio().id == portfolio.id
        assert len(repo.upserts) == 1
        service.upsert_portfolio(content)
        assert len(repo.upserts) == 2
