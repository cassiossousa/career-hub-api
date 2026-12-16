"""In-memory TouchpointRepository."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from job_tracker_api.domain.touchpoint_patch import TouchpointPatch
from job_tracker_api.domain.touchpoint_query import TouchpointQuery
from job_tracker_api.domain.touchpoints import (
    Touchpoint,
    TouchpointDraft,
    TouchpointSort,
)
from job_tracker_api.domain.validation import TouchpointId
from tests.support.fakes.builders import NOW
from tests.support.fakes.patching import pick, pick_clear


def _enum_filters(touchpoint: Touchpoint, query: TouchpointQuery) -> bool:
    return (
        (query.kind is None or touchpoint.kind == query.kind)
        and (query.channel is None or touchpoint.channel == query.channel)
        and (query.outcome is None or touchpoint.outcome == query.outcome)
    )


def _link_filters(touchpoint: Touchpoint, query: TouchpointQuery) -> bool:
    return (query.contact_id is None or touchpoint.contact_id == query.contact_id) and (
        query.application_id is None or touchpoint.application_id == query.application_id
    )


def _window_filters(touchpoint: Touchpoint, query: TouchpointQuery) -> bool:
    return (query.occurred_from is None or touchpoint.occurred_on >= query.occurred_from) and (
        query.occurred_to is None or touchpoint.occurred_on <= query.occurred_to
    )


def _text_filter(touchpoint: Touchpoint, query: TouchpointQuery) -> bool:
    if query.q is None:
        return True
    needle = query.q.lower()
    return needle in (touchpoint.company or "").lower() or needle in (touchpoint.role or "").lower()


def _matches(touchpoint: Touchpoint, query: TouchpointQuery) -> bool:
    return (
        _enum_filters(touchpoint, query)
        and _link_filters(touchpoint, query)
        and _window_filters(touchpoint, query)
        and _text_filter(touchpoint, query)
    )


class FakeTouchpointRepository:
    def __init__(self) -> None:
        self.touchpoints: list[Touchpoint] = []
        self._next_id = 1

    def list_filtered(self, query: TouchpointQuery) -> tuple[list[Touchpoint], int]:
        rows = [i for i in self.touchpoints if _matches(i, query)]
        reverse = query.sort is TouchpointSort.OCCURRED_DESC

        def _key(i: Touchpoint) -> tuple[object, ...]:
            at = i.occurred_at if i.occurred_at is not None else datetime.min.replace(tzinfo=UTC)
            return (i.occurred_on, at, i.id)

        rows.sort(key=_key, reverse=reverse)
        return rows[query.offset : query.offset + query.limit], len(rows)

    def get(self, touchpoint_id: TouchpointId) -> Touchpoint | None:
        return next((i for i in self.touchpoints if i.id == touchpoint_id), None)

    def add(self, draft: TouchpointDraft) -> Touchpoint:
        self._next_id += 1
        touchpoint = Touchpoint(
            id=TouchpointId(self._next_id),
            occurred_on=draft.occurred_on,
            kind=draft.kind,
            occurred_at=draft.occurred_at,
            channel=draft.channel,
            outcome=draft.outcome,
            contact_id=draft.contact_id,
            application_id=draft.application_id,
            company=draft.company,
            role=draft.role,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            salary_currency=draft.salary_currency,
            resume_kind=draft.resume_kind,
            resume_ref=draft.resume_ref,
            resume_id=draft.resume_id,
            notes=draft.notes,
            transcript=draft.transcript,
            tags=draft.tags,
            created_at=NOW,
            updated_at=NOW,
        )
        self.touchpoints.append(touchpoint)
        return touchpoint

    @staticmethod
    def _apply_schedule(touchpoint: Touchpoint, patch: TouchpointPatch) -> Touchpoint:
        return replace(
            touchpoint,
            occurred_on=pick(patch.occurred_on, touchpoint.occurred_on),
            occurred_at=pick_clear(
                patch.occurred_at, touchpoint.occurred_at, clear=patch.clear_occurred_at
            ),
            kind=pick(patch.kind, touchpoint.kind),
            channel=pick_clear(patch.channel, touchpoint.channel, clear=patch.clear_channel),
            outcome=pick_clear(patch.outcome, touchpoint.outcome, clear=patch.clear_outcome),
            tags=touchpoint.tags if patch.tags is None else patch.tags,
            updated_at=NOW,
        )

    @staticmethod
    def _apply_details(touchpoint: Touchpoint, patch: TouchpointPatch) -> Touchpoint:
        return replace(
            touchpoint,
            contact_id=pick_clear(
                patch.contact_id, touchpoint.contact_id, clear=patch.clear_contact_id
            ),
            application_id=pick_clear(
                patch.application_id,
                touchpoint.application_id,
                clear=patch.clear_application_id,
            ),
            company=pick_clear(patch.company, touchpoint.company, clear=patch.clear_company),
            role=pick_clear(patch.role, touchpoint.role, clear=patch.clear_role),
            salary_min=pick_clear(
                patch.salary_min, touchpoint.salary_min, clear=patch.clear_salary_min
            ),
            salary_max=pick_clear(
                patch.salary_max, touchpoint.salary_max, clear=patch.clear_salary_max
            ),
            salary_currency=pick_clear(
                patch.salary_currency,
                touchpoint.salary_currency,
                clear=patch.clear_salary_currency,
            ),
            resume_kind=pick_clear(
                patch.resume_kind, touchpoint.resume_kind, clear=patch.clear_resume_kind
            ),
            resume_ref=pick_clear(
                patch.resume_ref, touchpoint.resume_ref, clear=patch.clear_resume_ref
            ),
            resume_id=pick_clear(
                patch.resume_id, touchpoint.resume_id, clear=patch.clear_resume_id
            ),
            notes=pick_clear(patch.notes, touchpoint.notes, clear=patch.clear_notes),
            transcript=pick_clear(
                patch.transcript, touchpoint.transcript, clear=patch.clear_transcript
            ),
        )

    def update(self, touchpoint_id: TouchpointId, patch: TouchpointPatch) -> Touchpoint | None:
        touchpoint = self.get(touchpoint_id)
        if touchpoint is None:
            return None
        updated = self._apply_details(self._apply_schedule(touchpoint, patch), patch)
        self.touchpoints = [updated if i.id == touchpoint_id else i for i in self.touchpoints]
        return updated

    def delete(self, touchpoint_id: TouchpointId) -> bool:
        before = len(self.touchpoints)
        self.touchpoints = [i for i in self.touchpoints if i.id != touchpoint_id]
        return len(self.touchpoints) < before

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Touchpoint]:
        rows = [
            i
            for i in self.touchpoints
            if (i.occurred_at is not None and start <= i.occurred_at < end)
            or (i.occurred_at is None and start.date() <= i.occurred_on < end.date())
        ]
        rows.sort(key=lambda i: (i.occurred_on, i.id))
        return rows[:limit]
