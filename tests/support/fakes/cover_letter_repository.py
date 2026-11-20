"""In-memory CoverLetterRepository."""

from __future__ import annotations

from job_tracker_api.domain.cover_letters import CoverLetter, CoverLetterDraft
from job_tracker_api.domain.validation import ApplicationId, CoverLetterId
from tests.support.fakes.builders import NOW


class FakeCoverLetterRepository:
    def __init__(self) -> None:
        self.letters: dict[int, CoverLetter] = {}
        self._next_id = 1

    def get_by_application(self, application_id: ApplicationId) -> CoverLetter | None:
        return self.letters.get(int(application_id))

    def upsert(self, draft: CoverLetterDraft) -> CoverLetter:
        app_id = int(draft.application_id)
        existing = self.letters.get(app_id)
        self._next_id += 1 if existing is None else 0
        letter = CoverLetter(
            id=existing.id if existing is not None else CoverLetterId(self._next_id),
            application_id=draft.application_id,
            locale=draft.locale,
            subject=draft.subject,
            body_text=draft.body_text,
            created_at=existing.created_at if existing is not None else NOW,
            updated_at=NOW,
        )
        self.letters[app_id] = letter
        return letter

    def delete(self, application_id: ApplicationId) -> bool:
        return self.letters.pop(int(application_id), None) is not None
