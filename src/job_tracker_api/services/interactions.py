"""Interaction service: recruiter-interaction CRUD + referential checks.

Interactions are standalone records; linked rows (contact, application,
resume) are validated for existence and consistency — a ``resume_id`` must
belong to the interaction's ``application_id`` — but never required.
PATCH validates the *merged* state (patch over stored row) so partial salary
or link updates can't produce an inconsistent record. See
``.agents/context/0045-recruiter-interactions.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time

from job_tracker_api.domain.applications import ApplicationNotFoundError, ApplicationRepository
from job_tracker_api.domain.calendar import CalendarItem
from job_tracker_api.domain.contacts import ContactNotFoundError, ContactRepository
from job_tracker_api.domain.interactions import (
    Interaction,
    InteractionDraft,
    InteractionNotFoundError,
    InteractionPatch,
    InteractionQuery,
    InteractionRepository,
    validate_salary_expectation,
)
from job_tracker_api.domain.resumes import ResumeNotFoundError, ResumeRepository
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    InteractionId,
    ResumeId,
)
from job_tracker_api.services.interviews import CALENDAR_ROW_LIMIT


@dataclass(frozen=True, slots=True)
class _MergedState:
    """Effective field values after applying a patch over the stored row."""

    contact_id: ContactId | None
    application_id: ApplicationId | None
    resume_id: ResumeId | None
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None


class InteractionService:
    """Interaction CRUD with referential validation."""

    def __init__(
        self,
        interactions: InteractionRepository,
        contacts: ContactRepository,
        applications: ApplicationRepository,
        resumes: ResumeRepository,
    ) -> None:
        self._interactions = interactions
        self._contacts = contacts
        self._applications = applications
        self._resumes = resumes

    def list_interactions(self, query: InteractionQuery) -> tuple[list[Interaction], int]:
        return self._interactions.list_filtered(query)

    def get_interaction(self, interaction_id: InteractionId) -> Interaction:
        interaction = self._interactions.get(interaction_id)
        if interaction is None:
            raise InteractionNotFoundError(f"interaction {interaction_id} not found")
        return interaction

    def create_interaction(self, draft: InteractionDraft) -> Interaction:
        self._require_refs(draft.contact_id, draft.application_id, draft.resume_id)
        return self._interactions.add(draft)

    def update_interaction(
        self, interaction_id: InteractionId, patch: InteractionPatch
    ) -> Interaction:
        current = self._interactions.get(interaction_id)
        if current is None:
            raise InteractionNotFoundError(f"interaction {interaction_id} not found")
        merged = self._merged(current, patch)
        self._validate_merged(merged, changed=patch)
        updated = self._interactions.update(interaction_id, patch)
        if updated is None:
            raise InteractionNotFoundError(f"interaction {interaction_id} not found")
        return updated

    def delete_interaction(self, interaction_id: InteractionId) -> None:
        if not self._interactions.delete(interaction_id):
            raise InteractionNotFoundError(f"interaction {interaction_id} not found")

    def calendar_items(self, start: datetime, end: datetime) -> list[CalendarItem]:
        """Render interactions overlapping ``[start, end)`` as calendar items.

        Timed rows (``occurred_at`` set) become timed VEVENTs; date-only rows
        become all-day VEVENTs on ``occurred_on``.
        """
        rows = self._interactions.list_in_range(start, end, limit=CALENDAR_ROW_LIMIT)
        return [self._calendar_item(i) for i in rows]

    def _calendar_item(self, interaction: Interaction) -> CalendarItem:
        kind_label = interaction.kind.value.replace("_", " ").capitalize()
        subject = (
            interaction.role or interaction.company or self._contact_name(interaction.contact_id)
        )
        summary = f"{kind_label}: {subject}" if subject else f"{kind_label}"
        description_parts = [f"Kind: {interaction.kind.value}"]
        if interaction.channel is not None:
            description_parts.append(f"Channel: {interaction.channel.value}")
        if interaction.outcome is not None:
            description_parts.append(f"Outcome: {interaction.outcome.value}")
        if interaction.company and interaction.role:
            description_parts.append(f"{interaction.role} @ {interaction.company}")
        if interaction.notes:
            description_parts.append(interaction.notes)
        if interaction.occurred_at is not None:
            dtstart = interaction.occurred_at
            all_day = False
        else:
            dtstart = datetime.combine(interaction.occurred_on, time.min, tzinfo=UTC)
            all_day = True
        return CalendarItem(
            uid=f"interaction-{int(interaction.id)}@job-tracker",
            summary=summary,
            description="\n".join(description_parts),
            dtstart=dtstart,
            last_modified=interaction.updated_at,
            all_day=all_day,
        )

    def _contact_name(self, contact_id: ContactId | None) -> str | None:
        if contact_id is None:
            return None
        contact = self._contacts.get(contact_id)
        return contact.name if contact is not None else None

    def _require_refs(
        self,
        contact_id: ContactId | None,
        application_id: ApplicationId | None,
        resume_id: ResumeId | None,
    ) -> None:
        if contact_id is not None and self._contacts.get(contact_id) is None:
            raise ContactNotFoundError(f"contact {contact_id} not found")
        if application_id is not None and self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
        if resume_id is not None:
            self._require_resume(resume_id, application_id)

    def _require_resume(self, resume_id: ResumeId, application_id: ApplicationId | None) -> None:
        resume = self._resumes.get(resume_id)
        if resume is None:
            raise ResumeNotFoundError(f"resume {resume_id} not found")
        if application_id is None or resume.application_id != application_id:
            raise DomainValidationError(
                "resume_id must reference a resume of the interaction's application"
            )

    @staticmethod
    def _pick[T](new: T | None, current: T | None, *, clear: bool) -> T | None:
        if clear:
            return None
        return current if new is None else new

    def _merged(self, current: Interaction, patch: InteractionPatch) -> _MergedState:
        pick = self._pick
        return _MergedState(
            contact_id=pick(patch.contact_id, current.contact_id, clear=patch.clear_contact_id),
            application_id=pick(
                patch.application_id, current.application_id, clear=patch.clear_application_id
            ),
            resume_id=pick(patch.resume_id, current.resume_id, clear=patch.clear_resume_id),
            salary_min=pick(patch.salary_min, current.salary_min, clear=patch.clear_salary_min),
            salary_max=pick(patch.salary_max, current.salary_max, clear=patch.clear_salary_max),
            salary_currency=pick(
                patch.salary_currency,
                current.salary_currency,
                clear=patch.clear_salary_currency,
            ),
        )

    def _validate_merged(self, merged: _MergedState, *, changed: InteractionPatch) -> None:
        """Validate the post-patch state: refs that were (re)set must exist and
        stay consistent; the salary triple must remain coherent."""
        if changed.contact_id is not None and self._contacts.get(changed.contact_id) is None:
            raise ContactNotFoundError(f"contact {changed.contact_id} not found")
        if (
            changed.application_id is not None
            and self._applications.get(changed.application_id) is None
        ):
            raise ApplicationNotFoundError(f"application {changed.application_id} not found")
        resume_changed = changed.resume_id is not None or changed.clear_resume_id
        application_changed = changed.application_id is not None or changed.clear_application_id
        if merged.resume_id is not None and (resume_changed or application_changed):
            self._require_resume(merged.resume_id, merged.application_id)
        validate_salary_expectation(merged.salary_min, merged.salary_max, merged.salary_currency)
