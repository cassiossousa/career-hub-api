"""In-memory JobNoteRepository."""

from __future__ import annotations

from job_tracker_api.domain.job_notes import JobNote, JobNoteDraft
from job_tracker_api.domain.validation import JobId, JobNoteId
from tests.support.fakes.builders import NOW


class FakeJobNoteRepository:
    """In-memory JobNoteRepository."""

    def __init__(self) -> None:
        self.notes: list[JobNote] = []
        self._next_id = 1

    def add(self, draft: JobNoteDraft) -> JobNote:
        note = JobNote(
            id=JobNoteId(self._next_id),
            job_id=draft.job_id,
            body=draft.body,
            created_at=NOW,
        )
        self._next_id += 1
        self.notes.append(note)
        return note

    def list_by_job(self, job_id: JobId) -> tuple[JobNote, ...]:
        return tuple(n for n in self.notes if n.job_id == job_id)

    def delete(self, note_id: JobNoteId) -> bool:
        if all(n.id != note_id for n in self.notes):
            return False
        self.notes = [n for n in self.notes if n.id != note_id]
        return True
