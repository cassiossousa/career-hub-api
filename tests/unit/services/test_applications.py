"""ApplicationService tests with in-memory fake repositories."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationFilter,
    ApplicationNotFoundError,
    ApplicationPatch,
    ApplicationStatus,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    JobNotFoundError,
    PortfolioId,
    PortfolioNotFoundError,
)
from job_tracker_api.services.applications import ApplicationService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    portfolio,
)


class TestApplicationService:
    def _setup(self, with_portfolio: bool = True) -> ApplicationService:
        jobs = FakeJobRepository([job(7)])
        apps = FakeApplicationRepository()
        portfolio_repo = FakePortfolioRepository(portfolio() if with_portfolio else None)
        self.resumes = FakeResumeRepository()
        return ApplicationService(apps, jobs, portfolio_repo, self.resumes)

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

    def test_status_transition_marks_resume_submitted(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        service.update_application(app.id, ApplicationPatch(status=ApplicationStatus.APPLIED))
        assert self.resumes.marked == [app.id]

    def test_saved_status_does_not_mark_resume(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        service.update_application(app.id, ApplicationPatch(notes="note"))
        assert self.resumes.marked == []
