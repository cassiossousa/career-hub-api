"""In-memory ResumeRepository keyed by application id."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.resumes import Resume, ResumeContent
from job_tracker_api.domain.validation import ApplicationId, ResumeId
from tests.support.fakes.builders import NOW


class FakeResumeRepository:
    """In-memory ResumeRepository keyed by application id."""

    def __init__(self) -> None:
        self.resumes: list[Resume] = []
        self._next_id = 1
        self.marked: list[ApplicationId] = []

    def get(self, resume_id: ResumeId) -> Resume | None:
        return next((r for r in self.resumes if r.id == resume_id), None)

    def get_by_application(self, application_id: ApplicationId) -> Resume | None:
        return next((r for r in self.resumes if r.application_id == application_id), None)

    def list(self, *, limit: int, offset: int) -> tuple[list[Resume], int]:
        return self.resumes[offset : offset + limit], len(self.resumes)

    def upsert_for_application(
        self,
        application_id: ApplicationId,
        content: ResumeContent,
        *,
        submitted: bool,
    ) -> Resume:
        existing = self.get_by_application(application_id)
        if existing is not None:
            updated = replace(
                existing,
                content=content,
                submitted_at=existing.submitted_at or (NOW if submitted else None),
                updated_at=NOW,
            )
            self.resumes = [updated if r.id == existing.id else r for r in self.resumes]
            return updated
        self._next_id += 1
        resume = Resume(
            id=ResumeId(self._next_id),
            application_id=application_id,
            content=content,
            submitted_at=NOW if submitted else None,
            created_at=NOW,
            updated_at=NOW,
        )
        self.resumes.append(resume)
        return resume

    def mark_submitted(self, application_id: ApplicationId) -> None:
        self.marked.append(application_id)
        resume = self.get_by_application(application_id)
        if resume is not None and resume.submitted_at is None:
            updated = replace(resume, submitted_at=NOW)
            self.resumes = [updated if r.id == resume.id else r for r in self.resumes]
