"""Cover letter service: get/upsert/delete per application."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    ApplicationNotFoundError,
    ApplicationRepository,
)
from job_tracker_api.domain.cover_letters import (
    CoverLetter,
    CoverLetterDraft,
    CoverLetterNotFoundError,
    CoverLetterRepository,
)
from job_tracker_api.domain.validation import ApplicationId


class CoverLetterService:
    """Cover letter lifecycle; stays editable for the application's life."""

    def __init__(self, letters: CoverLetterRepository, applications: ApplicationRepository) -> None:
        self._letters = letters
        self._applications = applications

    def get_letter(self, application_id: ApplicationId) -> CoverLetter:
        self._require_application(application_id)
        letter = self._letters.get_by_application(application_id)
        if letter is None:
            raise CoverLetterNotFoundError(f"application {application_id} has no cover letter")
        return letter

    def upsert_letter(self, draft: CoverLetterDraft) -> CoverLetter:
        self._require_application(draft.application_id)
        return self._letters.upsert(draft)

    def delete_letter(self, application_id: ApplicationId) -> None:
        self._require_application(application_id)
        if not self._letters.delete(application_id):
            raise CoverLetterNotFoundError(f"application {application_id} has no cover letter")

    def _require_application(self, application_id: ApplicationId) -> None:
        if self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
