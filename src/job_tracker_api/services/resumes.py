"""Resume service: validated per-application resume documents."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    ApplicationNotFoundError,
    ApplicationRepository,
    ApplicationStatus,
)
from job_tracker_api.domain.resumes import (
    Resume,
    ResumeContent,
    ResumeDraft,
    ResumeLockedError,
    ResumeNotFoundError,
    ResumeRepository,
)
from job_tracker_api.domain.validation import ApplicationId, DuplicateJobError, ResumeId


class ResumeService:
    """Resume service: lock-on-submit semantics for application resumes."""

    def __init__(
        self,
        resumes: ResumeRepository,
        applications: ApplicationRepository,
    ) -> None:
        self._resumes = resumes
        self._applications = applications

    def list_resumes(self, *, limit: int, offset: int) -> tuple[list[Resume], int]:
        return self._resumes.list(limit=limit, offset=offset)

    def get_resume(self, resume_id: ResumeId) -> Resume:
        resume = self._resumes.get(resume_id)
        if resume is None:
            raise ResumeNotFoundError(f"resume {resume_id} not found")
        return resume

    def get_for_application(self, application_id: ApplicationId) -> Resume:
        resume = self._resumes.get_by_application(application_id)
        if resume is None:
            raise ResumeNotFoundError(f"application {application_id} has no resume")
        return resume

    def create_for_application(self, draft: ResumeDraft) -> Resume:
        application = self._applications.get(draft.application_id)
        if application is None:
            raise ApplicationNotFoundError(f"application {draft.application_id} not found")
        if self._resumes.get_by_application(draft.application_id) is not None:
            raise DuplicateJobError("application already has a resume")
        return self._resumes.upsert_for_application(
            draft.application_id,
            draft.content,
            submitted=application.status is not ApplicationStatus.SAVED,
        )

    def put_for_application(self, application_id: ApplicationId, content: ResumeContent) -> Resume:
        """Upsert the application's resume; locked once submitted."""
        application = self._applications.get(application_id)
        if application is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        existing = self._resumes.get_by_application(application_id)
        submitted = application.status is not ApplicationStatus.SAVED
        if existing is not None and submitted:
            raise ResumeLockedError(
                f"resume for application {application_id} was already submitted"
            )
        return self._resumes.upsert_for_application(application_id, content, submitted=submitted)

    def update_resume(self, resume_id: ResumeId, content: ResumeContent) -> Resume:
        """Replace a resume's document by id; same lock rule applies."""
        resume = self.get_resume(resume_id)
        return self.put_for_application(resume.application_id, content)
