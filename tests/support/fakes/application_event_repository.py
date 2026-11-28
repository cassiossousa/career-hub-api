"""In-memory ApplicationEventRepository."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from job_tracker_api.domain.application_events import (
    ApplicationEvent,
    ApplicationEventDraft,
    ApplicationEventKind,
)
from job_tracker_api.domain.validation import ApplicationEventId, ApplicationId
from tests.support.fakes.builders import NOW


class FakeApplicationEventRepository:
    def __init__(self) -> None:
        self.events: list[ApplicationEvent] = []
        self._next_id = 1

    def list_by_application(
        self,
        application_id: ApplicationId,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[ApplicationEvent], int]:
        rows = [e for e in self.events if e.application_id == application_id]
        rows.reverse()
        return rows[offset : offset + limit], len(rows)

    def add(self, draft: ApplicationEventDraft) -> ApplicationEvent:
        self._next_id += 1
        event = ApplicationEvent(
            id=ApplicationEventId(self._next_id),
            application_id=draft.application_id,
            kind=draft.kind,
            payload=draft.payload,
            created_at=NOW,
        )
        self.events.append(event)
        return event

    @staticmethod
    def _payload_int(payload: Mapping[str, object], key: str) -> int:
        value = payload.get(key, 0)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    def llm_tokens_since(self, since: datetime) -> int:
        total = 0
        for event in self.events:
            if event.kind not in (
                ApplicationEventKind.APPLY_LLM_DRAFT,
                ApplicationEventKind.RESUME_TAILORING,
            ):
                continue
            if event.created_at < since:
                continue
            total += self._payload_int(event.payload, "tokens_in") + self._payload_int(
                event.payload, "tokens_out"
            )
        return total
