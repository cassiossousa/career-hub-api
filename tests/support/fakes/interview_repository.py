"""In-memory InterviewRepository."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from job_tracker_api.domain.interviews import (
    Interview,
    InterviewDraft,
    InterviewPatch,
)
from job_tracker_api.domain.validation import ApplicationId, InterviewId
from tests.support.fakes.builders import NOW
from tests.support.fakes.patching import pick, pick_clear


class FakeInterviewRepository:
    def __init__(self) -> None:
        self.interviews: list[Interview] = []
        self._next_id = 1

    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Interview], int]:
        rows = [i for i in self.interviews if i.application_id == application_id]
        rows.sort(key=lambda i: (i.scheduled_at, i.id))
        return rows[offset : offset + limit], len(rows)

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interview]:
        rows = [i for i in self.interviews if start <= i.scheduled_at < end]
        rows.sort(key=lambda i: (i.scheduled_at, i.id))
        return rows[:limit]

    def get(self, interview_id: InterviewId) -> Interview | None:
        return next((i for i in self.interviews if i.id == interview_id), None)

    def add(self, draft: InterviewDraft) -> Interview:
        self._next_id += 1
        interview = Interview(
            id=InterviewId(self._next_id),
            application_id=draft.application_id,
            scheduled_at=draft.scheduled_at,
            duration_minutes=draft.duration_minutes,
            mode=draft.mode,
            outcome=draft.outcome,
            round_label=draft.round_label,
            location=draft.location,
            notes=draft.notes,
            created_at=NOW,
            updated_at=NOW,
        )
        self.interviews.append(interview)
        return interview

    def update(self, interview_id: InterviewId, patch: InterviewPatch) -> Interview | None:
        interview = self.get(interview_id)
        if interview is None:
            return None
        updated = replace(
            interview,
            scheduled_at=pick(patch.scheduled_at, interview.scheduled_at),
            duration_minutes=pick_clear(
                patch.duration_minutes, interview.duration_minutes, clear=patch.clear_duration
            ),
            mode=pick(patch.mode, interview.mode),
            outcome=pick(patch.outcome, interview.outcome),
            round_label=pick_clear(
                patch.round_label, interview.round_label, clear=patch.clear_round_label
            ),
            location=pick_clear(patch.location, interview.location, clear=patch.clear_location),
            notes=pick_clear(patch.notes, interview.notes, clear=patch.clear_notes),
            updated_at=NOW,
        )
        self.interviews = [updated if i.id == interview_id else i for i in self.interviews]
        return updated

    def delete(self, interview_id: InterviewId) -> bool:
        before = len(self.interviews)
        self.interviews = [i for i in self.interviews if i.id != interview_id]
        return len(self.interviews) < before
