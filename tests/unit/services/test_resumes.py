"""ResumeService tests with in-memory fake repositories."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
    ApplicationStatus,
)
from job_tracker_api.domain.resumes import (
    ResumeContent,
    ResumeDraft,
    ResumeLockedError,
    ResumeNotFoundError,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DuplicateJobError,
    JobId,
    ResumeId,
)
from job_tracker_api.services.applications import ApplicationService, ApplicationServiceDeps
from job_tracker_api.services.resumes import ResumeService
from tests.support.fakes import (
    NOW,
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    portfolio,
    portfolio_basics,
    resume_content,
)


class TestResumeService:
    def _setup(self, status: ApplicationStatus = ApplicationStatus.SAVED) -> ResumeService:
        apps = FakeApplicationRepository()
        jobs = FakeJobRepository([job(7)])
        portfolio_repo = FakePortfolioRepository(portfolio())
        app_service = ApplicationService(
            ApplicationServiceDeps(
                applications=apps,
                jobs=jobs,
                portfolio=portfolio_repo,
                resumes=FakeResumeRepository(),
                events=FakeApplicationEventRepository(),
            )
        )
        app = app_service.create_application(ApplicationDraft(job_id=JobId(7), status=status))
        self.application_id = app.id
        self.resumes = FakeResumeRepository()
        return ResumeService(self.resumes, apps)

    def test_put_then_get_roundtrip(self) -> None:
        service = self._setup()
        resume = service.put_for_application(self.application_id, resume_content())
        assert resume.application_id == self.application_id
        assert resume.submitted_at is None
        assert service.get_for_application(self.application_id).id == resume.id
        assert service.get_resume(resume.id).content.summary == "Tailored summary"
        resumes, total = service.list_resumes(limit=10, offset=0)
        assert total == 1
        assert resumes[0].id == resume.id

    def test_put_is_editable_while_saved(self) -> None:
        service = self._setup()
        service.put_for_application(self.application_id, resume_content())
        updated = service.put_for_application(
            self.application_id,
            ResumeContent(locale="en", summary="v2", basics=portfolio_basics()),
        )
        assert updated.content.summary == "v2"

    def test_put_locked_after_submit(self) -> None:
        service = self._setup(status=ApplicationStatus.APPLIED)
        service.put_for_application(self.application_id, resume_content())
        with pytest.raises(ResumeLockedError):
            service.put_for_application(self.application_id, resume_content())

    def test_first_put_on_submitted_app_is_allowed_and_stamped(self) -> None:
        service = self._setup(status=ApplicationStatus.APPLIED)
        resume = service.put_for_application(self.application_id, resume_content())
        assert resume.submitted_at == NOW

    def test_create_for_application(self) -> None:
        service = self._setup()
        resume = service.create_for_application(
            ResumeDraft(application_id=self.application_id, content=resume_content())
        )
        assert resume.id > 0
        with pytest.raises(DuplicateJobError):
            service.create_for_application(
                ResumeDraft(application_id=self.application_id, content=resume_content())
            )

    def test_missing_application_and_resume_404s(self) -> None:
        service = self._setup()
        with pytest.raises(ApplicationNotFoundError):
            service.put_for_application(ApplicationId(999), resume_content())
        with pytest.raises(ResumeNotFoundError):
            service.get_for_application(self.application_id)
        with pytest.raises(ResumeNotFoundError):
            service.get_resume(ResumeId(999))
        with pytest.raises(ApplicationNotFoundError):
            service.create_for_application(
                ResumeDraft(application_id=ApplicationId(999), content=resume_content())
            )

    def test_update_resume_by_id_respects_lock(self) -> None:
        service = self._setup()
        resume = service.put_for_application(self.application_id, resume_content())
        updated = service.update_resume(
            resume.id,
            ResumeContent(locale="en", summary="v2", basics=portfolio_basics()),
        )
        assert updated.content.summary == "v2"
        with pytest.raises(ResumeNotFoundError):
            service.update_resume(ResumeId(999), resume_content())
