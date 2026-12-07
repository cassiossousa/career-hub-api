"""In-memory InteractionRepository."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from job_tracker_api.domain.interactions import (
    Interaction,
    InteractionDraft,
    InteractionPatch,
    InteractionQuery,
    InteractionSort,
)
from job_tracker_api.domain.validation import InteractionId
from tests.support.fakes.builders import NOW
from tests.support.fakes.patching import pick, pick_clear


class FakeInteractionRepository:
    def __init__(self) -> None:
        self.interactions: list[Interaction] = []
        self._next_id = 1

    def list_filtered(self, query: InteractionQuery) -> tuple[list[Interaction], int]:
        rows = [
            i
            for i in self.interactions
            if (query.kind is None or i.kind == query.kind)
            and (query.channel is None or i.channel == query.channel)
            and (query.outcome is None or i.outcome == query.outcome)
            and (query.contact_id is None or i.contact_id == query.contact_id)
            and (query.application_id is None or i.application_id == query.application_id)
            and (query.occurred_from is None or i.occurred_on >= query.occurred_from)
            and (query.occurred_to is None or i.occurred_on <= query.occurred_to)
            and (
                query.q is None
                or query.q.lower() in (i.company or "").lower()
                or query.q.lower() in (i.role or "").lower()
            )
        ]
        reverse = query.sort is InteractionSort.OCCURRED_DESC

        def _key(i: Interaction) -> tuple[object, ...]:
            at = i.occurred_at if i.occurred_at is not None else datetime.min.replace(tzinfo=UTC)
            return (i.occurred_on, at, i.id)

        rows.sort(key=_key, reverse=reverse)
        return rows[query.offset : query.offset + query.limit], len(rows)

    def get(self, interaction_id: InteractionId) -> Interaction | None:
        return next((i for i in self.interactions if i.id == interaction_id), None)

    def add(self, draft: InteractionDraft) -> Interaction:
        self._next_id += 1
        interaction = Interaction(
            id=InteractionId(self._next_id),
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
        self.interactions.append(interaction)
        return interaction

    def update(self, interaction_id: InteractionId, patch: InteractionPatch) -> Interaction | None:
        interaction = self.get(interaction_id)
        if interaction is None:
            return None
        updated = replace(
            interaction,
            occurred_on=pick(patch.occurred_on, interaction.occurred_on),
            occurred_at=pick_clear(
                patch.occurred_at, interaction.occurred_at, clear=patch.clear_occurred_at
            ),
            kind=pick(patch.kind, interaction.kind),
            channel=pick_clear(patch.channel, interaction.channel, clear=patch.clear_channel),
            outcome=pick_clear(patch.outcome, interaction.outcome, clear=patch.clear_outcome),
            contact_id=pick_clear(
                patch.contact_id, interaction.contact_id, clear=patch.clear_contact_id
            ),
            application_id=pick_clear(
                patch.application_id,
                interaction.application_id,
                clear=patch.clear_application_id,
            ),
            company=pick_clear(patch.company, interaction.company, clear=patch.clear_company),
            role=pick_clear(patch.role, interaction.role, clear=patch.clear_role),
            salary_min=pick_clear(
                patch.salary_min, interaction.salary_min, clear=patch.clear_salary_min
            ),
            salary_max=pick_clear(
                patch.salary_max, interaction.salary_max, clear=patch.clear_salary_max
            ),
            salary_currency=pick_clear(
                patch.salary_currency,
                interaction.salary_currency,
                clear=patch.clear_salary_currency,
            ),
            resume_kind=pick_clear(
                patch.resume_kind, interaction.resume_kind, clear=patch.clear_resume_kind
            ),
            resume_ref=pick_clear(
                patch.resume_ref, interaction.resume_ref, clear=patch.clear_resume_ref
            ),
            resume_id=pick_clear(
                patch.resume_id, interaction.resume_id, clear=patch.clear_resume_id
            ),
            notes=pick_clear(patch.notes, interaction.notes, clear=patch.clear_notes),
            transcript=pick_clear(
                patch.transcript, interaction.transcript, clear=patch.clear_transcript
            ),
            tags=interaction.tags if patch.tags is None else patch.tags,
            updated_at=NOW,
        )
        self.interactions = [updated if i.id == interaction_id else i for i in self.interactions]
        return updated

    def delete(self, interaction_id: InteractionId) -> bool:
        before = len(self.interactions)
        self.interactions = [i for i in self.interactions if i.id != interaction_id]
        return len(self.interactions) < before

    def list_in_range(self, start: datetime, end: datetime, *, limit: int) -> list[Interaction]:
        rows = [
            i
            for i in self.interactions
            if (i.occurred_at is not None and start <= i.occurred_at < end)
            or (i.occurred_at is None and start.date() <= i.occurred_on < end.date())
        ]
        rows.sort(key=lambda i: (i.occurred_on, i.id))
        return rows[:limit]
