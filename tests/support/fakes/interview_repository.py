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
            scheduled_at=(
                interview.scheduled_at if patch.scheduled_at is None else patch.scheduled_at
            ),
            duration_minutes=(
                None
                if patch.clear_duration
                else (
                    interview.duration_minutes
                    if patch.duration_minutes is None
                    else patch.duration_minutes
                )
            ),
            mode=interview.mode if patch.mode is None else patch.mode,
            outcome=interview.outcome if patch.outcome is None else patch.outcome,
            round_label=(
                None
                if patch.clear_round_label
                else (interview.round_label if patch.round_label is None else patch.round_label)
            ),
            location=(
                None
                if patch.clear_location
                else (interview.location if patch.location is None else patch.location)
            ),
            notes=(
                None
                if patch.clear_notes
                else (interview.notes if patch.notes is None else patch.notes)
            ),
            updated_at=NOW,
        )
        self.interviews = [updated if i.id == interview_id else i for i in self.interviews]
        return updated

    def delete(self, interview_id: InterviewId) -> bool:
        before = len(self.interviews)
        self.interviews = [i for i in self.interviews if i.id != interview_id]
        return len(self.interviews) < before
