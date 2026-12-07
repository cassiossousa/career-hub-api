"""InterviewService tests with in-memory fake repositories."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
    ApplicationPatch,
)
from job_tracker_api.domain.calendar import CalendarItem
from job_tracker_api.domain.interviews import (
    InterviewDraft,
    InterviewNotFoundError,
    InterviewOutcome,
    InterviewPatch,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    InterviewId,
    JobId,
)
from job_tracker_api.services.applications import ApplicationService, ApplicationServiceDeps
from job_tracker_api.services.interviews import InterviewService
from tests.support.fakes import (
    NOW,
    FakeApplicationEventRepository,
    FakeApplicationRepository,
    FakeInterviewRepository,
    FakeJobRepository,
    FakePortfolioRepository,
    FakeResumeRepository,
    job,
    portfolio,
)

AT = NOW + timedelta(days=7)


class TestInterviewService:
    def _setup(
        self,
    ) -> tuple[InterviewService, ApplicationId, FakeApplicationRepository]:
        jobs = FakeJobRepository([job(7)])
        apps = FakeApplicationRepository()
        app_service = ApplicationService(
            ApplicationServiceDeps(
                applications=apps,
                jobs=jobs,
                portfolio=FakePortfolioRepository(portfolio()),
                resumes=FakeResumeRepository(),
                events=FakeApplicationEventRepository(),
            )
        )
        app = app_service.create_application(ApplicationDraft(job_id=JobId(7)))
        service = InterviewService(FakeInterviewRepository(), apps, jobs)
        return service, app.id, apps

    def test_crud_roundtrip(self) -> None:
        service, app_id, _ = self._setup()
        created = service.create_interview(
            InterviewDraft(
                application_id=app_id,
                scheduled_at=AT,
                duration_minutes=45,
                round_label="Technical screen",
            )
        )
        assert created.outcome is InterviewOutcome.PENDING
        listed, total = service.list_for_application(app_id, limit=10, offset=0)
        assert total == 1
        assert listed[0].id == created.id
        assert service.get_interview(created.id).round_label == "Technical screen"

        updated = service.update_interview(
            created.id,
            InterviewPatch(outcome=InterviewOutcome.COMPLETED, clear_location=True),
        )
        assert updated.outcome is InterviewOutcome.COMPLETED
        service.delete_interview(created.id)
        with pytest.raises(InterviewNotFoundError):
            service.get_interview(created.id)

    def test_requires_existing_application(self) -> None:
        service, _, _ = self._setup()
        with pytest.raises(ApplicationNotFoundError):
            service.create_interview(
                InterviewDraft(application_id=ApplicationId(999), scheduled_at=AT)
            )
        with pytest.raises(ApplicationNotFoundError):
            service.list_for_application(ApplicationId(999), limit=10, offset=0)

    def test_patch_with_naive_scheduled_at_rejected(self) -> None:
        service, app_id, _ = self._setup()
        created = service.create_interview(InterviewDraft(application_id=app_id, scheduled_at=AT))
        with pytest.raises(DomainValidationError):
            service.update_interview(
                created.id,
                InterviewPatch(
                    scheduled_at=datetime(2026, 5, 1, 10, 0, tzinfo=UTC).replace(tzinfo=None)
                ),
            )

    def test_missing_interview_404s(self) -> None:
        service, _, _ = self._setup()
        with pytest.raises(InterviewNotFoundError):
            service.get_interview(InterviewId(999))
        with pytest.raises(InterviewNotFoundError):
            service.update_interview(InterviewId(999), InterviewPatch(notes="x"))
        with pytest.raises(InterviewNotFoundError):
            service.delete_interview(InterviewId(999))

    def test_calendar_feed_includes_interviews_and_follow_ups(self) -> None:
        service, app_id, apps = self._setup()
        service.create_interview(
            InterviewDraft(
                application_id=app_id,
                scheduled_at=AT,
                duration_minutes=60,
                round_label="Onsite",
            )
        )
        apps.update(app_id, ApplicationPatch(follow_up_at=AT + timedelta(days=1)))

        ics = service.calendar_feed(AT - timedelta(days=1), AT + timedelta(days=2))
        assert "BEGIN:VCALENDAR" in ics
        assert "UID:interview-" in ics
        assert "UID:followup-" in ics
        assert "DTSTART;VALUE=DATE:" in ics  # follow-up renders all-day
        assert "Job 7 @ Acme" in ics

    def test_calendar_feed_empty_window(self) -> None:
        service, _, _ = self._setup()
        ics = service.calendar_feed(
            datetime(2030, 1, 1, tzinfo=UTC), datetime(2030, 1, 2, tzinfo=UTC)
        )
        assert "BEGIN:VCALENDAR" in ics
        assert "BEGIN:VEVENT" not in ics

    def test_calendar_feed_merges_extra_items(self) -> None:
        service, _, _ = self._setup()
        extra = CalendarItem(
            uid="interaction-42@job-tracker",
            summary="Conversation: Acme",
            dtstart=datetime(2026, 5, 1, 9, 0, tzinfo=UTC),
            last_modified=NOW,
        )
        ics = service.calendar_feed(
            datetime(2026, 4, 1, tzinfo=UTC),
            datetime(2026, 6, 1, tzinfo=UTC),
            extra_items=[extra],
        )
        assert "UID:interaction-42@job-tracker" in ics
        assert "SUMMARY:Conversation: Acme" in ics
