"""Interview service: scheduling, CRUD, and iCalendar feed assembly."""

from __future__ import annotations

from datetime import datetime, timedelta

from job_tracker_api.domain.applications import (
    Application,
    ApplicationNotFoundError,
    ApplicationRepository,
)
from job_tracker_api.domain.calendar import CalendarItem, render_ics
from job_tracker_api.domain.interviews import (
    Interview,
    InterviewDraft,
    InterviewNotFoundError,
    InterviewPatch,
    InterviewRepository,
)
from job_tracker_api.domain.jobs import Job, JobRepository
from job_tracker_api.domain.validation import ApplicationId, InterviewId, JobId

CALENDAR_ROW_LIMIT = 500
DEFAULT_EVENT_MINUTES = 60


class InterviewService:
    """Interview scheduling plus the deterministic calendar feed."""

    def __init__(
        self,
        interviews: InterviewRepository,
        applications: ApplicationRepository,
        jobs: JobRepository,
    ) -> None:
        self._interviews = interviews
        self._applications = applications
        self._jobs = jobs

    def list_for_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Interview], int]:
        self._require_application(application_id)
        return self._interviews.list_by_application(application_id, limit=limit, offset=offset)

    def get_interview(self, interview_id: InterviewId) -> Interview:
        interview = self._interviews.get(interview_id)
        if interview is None:
            raise InterviewNotFoundError(f"interview {interview_id} not found")
        return interview

    def create_interview(self, draft: InterviewDraft) -> Interview:
        self._require_application(draft.application_id)
        return self._interviews.add(draft)

    def update_interview(self, interview_id: InterviewId, patch: InterviewPatch) -> Interview:
        updated = self._interviews.update(interview_id, patch)
        if updated is None:
            raise InterviewNotFoundError(f"interview {interview_id} not found")
        return updated

    def delete_interview(self, interview_id: InterviewId) -> None:
        if not self._interviews.delete(interview_id):
            raise InterviewNotFoundError(f"interview {interview_id} not found")

    def calendar_feed(
        self,
        start: datetime,
        end: datetime,
        extra_items: list[CalendarItem] | None = None,
    ) -> str:
        """Render interviews + due follow-ups + extras in ``[start, end)`` as iCalendar."""
        interviews = self._interviews.list_in_range(start, end, limit=CALENDAR_ROW_LIMIT)
        follow_ups = self._applications.list_follow_ups(start, end)

        app_ids = {i.application_id for i in interviews}
        app_ids.update(a.id for a in follow_ups)
        apps = {a.id: a for a in self._applications.list_by_ids(tuple(app_ids))}
        job_ids = tuple({a.job_id for a in apps.values()})
        jobs = self._jobs.get_many(job_ids)

        items: list[CalendarItem] = []
        for interview in interviews:
            items.append(self._interview_item(interview, apps, jobs))
        for app in follow_ups:
            item = self._follow_up_item(app, jobs)
            if item is not None:
                items.append(item)
        if extra_items:
            items.extend(extra_items)
        items.sort(key=lambda i: (i.dtstart, i.uid))
        return render_ics(items)

    def _require_application(self, application_id: ApplicationId) -> None:
        if self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")

    @staticmethod
    def _context(
        application_id: ApplicationId,
        apps: dict[ApplicationId, Application],
        jobs: dict[JobId, Job],
    ) -> tuple[str, str]:
        app = apps.get(application_id)
        job = jobs.get(app.job_id) if app is not None else None
        title = job.title if job is not None else f"application {int(application_id)}"
        company = job.company if job is not None else "unknown company"
        return title, company

    def _interview_item(
        self,
        interview: Interview,
        apps: dict[ApplicationId, Application],
        jobs: dict[JobId, Job],
    ) -> CalendarItem:
        title, company = self._context(interview.application_id, apps, jobs)
        label = interview.round_label or interview.mode.value.replace("_", " ")
        minutes = interview.duration_minutes or DEFAULT_EVENT_MINUTES
        description_parts = [f"{title} @ {company}", f"Mode: {interview.mode.value}"]
        if interview.location:
            description_parts.append(f"Location: {interview.location}")
        if interview.notes:
            description_parts.append(interview.notes)
        return CalendarItem(
            uid=f"interview-{int(interview.id)}@job-tracker",
            summary=f"Interview ({label}): {title} @ {company}",
            description="\n".join(description_parts),
            dtstart=interview.scheduled_at,
            dtend=interview.scheduled_at + timedelta(minutes=minutes),
            last_modified=interview.updated_at,
        )

    @staticmethod
    def _follow_up_item(app: Application, jobs: dict[JobId, Job]) -> CalendarItem | None:
        if app.follow_up_at is None:
            return None
        job = jobs.get(app.job_id)
        title = job.title if job is not None else f"application {int(app.id)}"
        company = job.company if job is not None else "unknown company"
        return CalendarItem(
            uid=f"followup-{int(app.id)}@job-tracker",
            summary=f"Follow up: {title} @ {company}",
            description=f"Scheduled follow-up for {title} @ {company}",
            dtstart=app.follow_up_at,
            last_modified=app.updated_at,
            all_day=True,
        )
