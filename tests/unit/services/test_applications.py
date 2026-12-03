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
from job_tracker_api.services.applications import ApplicationService, ApplicationServiceDeps
from tests.support.fakes import (
    NOW,
    FakeApplicationEventRepository,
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
        self.events = FakeApplicationEventRepository()
        return ApplicationService(
            ApplicationServiceDeps(
                applications=apps,
                jobs=jobs,
                portfolio=portfolio_repo,
                resumes=self.resumes,
                events=self.events,
            )
        )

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


class TestApplicationEvents:
    def _setup(self) -> ApplicationService:
        jobs = FakeJobRepository([job(7)])
        self.events = FakeApplicationEventRepository()
        return ApplicationService(
            ApplicationServiceDeps(
                applications=FakeApplicationRepository(),
                jobs=jobs,
                portfolio=FakePortfolioRepository(portfolio()),
                resumes=FakeResumeRepository(),
                events=self.events,
            )
        )

    def test_create_emits_created_event(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        assert len(self.events.events) == 1
        event = self.events.events[0]
        assert event.application_id == app.id
        assert event.kind.value == "created"
        assert event.payload == {"status": "saved"}

    def test_status_change_emits_event_with_transition(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        service.update_application(app.id, ApplicationPatch(status=ApplicationStatus.APPLIED))
        kinds = [e.kind.value for e in self.events.events]
        assert kinds == ["created", "status_changed"]
        assert self.events.events[1].payload == {"from": "saved", "to": "applied"}

    def test_same_status_emits_no_event(self) -> None:
        service = self._setup()
        app = service.create_application(
            ApplicationDraft(job_id=JobId(7), status=ApplicationStatus.APPLIED)
        )
        service.update_application(app.id, ApplicationPatch(status=ApplicationStatus.APPLIED))
        assert [e.kind.value for e in self.events.events] == ["created"]

    def test_note_edit_emits_note_added(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        service.update_application(app.id, ApplicationPatch(notes="recruiter call"))
        assert self.events.events[-1].kind.value == "note_added"

    def test_follow_up_set_and_clear_emit_events(self) -> None:
        service = self._setup()
        app = service.create_application(ApplicationDraft(job_id=JobId(7)))
        when = NOW.replace(day=15)
        service.update_application(app.id, ApplicationPatch(follow_up_at=when))
        service.update_application(app.id, ApplicationPatch(clear_follow_up=True))
        kinds = [e.kind.value for e in self.events.events]
        assert kinds == ["created", "follow_up_set", "follow_up_cleared"]
        assert self.events.events[1].payload == {"at": when.isoformat()}

    def test_list_events_404_for_missing_application(self) -> None:
        service = self._setup()
        with pytest.raises(ApplicationNotFoundError):
            service.list_events(ApplicationId(999), limit=10, offset=0)
