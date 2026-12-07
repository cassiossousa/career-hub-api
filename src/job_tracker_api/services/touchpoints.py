"""Touchpoint service: recruiter-touchpoint CRUD + referential checks.

Touchpoints are standalone records; linked rows (contact, application,
resume) are validated for existence and consistency — a ``resume_id`` must
belong to the touchpoint's ``application_id`` — but never required.
PATCH validates the *merged* state (patch over stored row) so partial salary
or link updates can't produce an inconsistent record. See
``.agents/context/0045-recruiter-touchpoints.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time

from job_tracker_api.domain.applications import ApplicationNotFoundError, ApplicationRepository
from job_tracker_api.domain.calendar import CalendarItem
from job_tracker_api.domain.contacts import ContactNotFoundError, ContactRepository
from job_tracker_api.domain.resumes import ResumeNotFoundError, ResumeRepository
from job_tracker_api.domain.touchpoint_patch import TouchpointPatch
from job_tracker_api.domain.touchpoint_query import TouchpointQuery, TouchpointRepository
from job_tracker_api.domain.touchpoints import (
    Touchpoint,
    TouchpointDraft,
    TouchpointNotFoundError,
    validate_salary_expectation,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    ResumeId,
    TouchpointId,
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


class TouchpointService:
    """Touchpoint CRUD with referential validation."""

    def __init__(
        self,
        touchpoints: TouchpointRepository,
        contacts: ContactRepository,
        applications: ApplicationRepository,
        resumes: ResumeRepository,
    ) -> None:
        self._touchpoints = touchpoints
        self._contacts = contacts
        self._applications = applications
        self._resumes = resumes

    def list_touchpoints(self, query: TouchpointQuery) -> tuple[list[Touchpoint], int]:
        return self._touchpoints.list_filtered(query)

    def get_touchpoint(self, touchpoint_id: TouchpointId) -> Touchpoint:
        touchpoint = self._touchpoints.get(touchpoint_id)
        if touchpoint is None:
            raise TouchpointNotFoundError(f"touchpoint {touchpoint_id} not found")
        return touchpoint

    def create_touchpoint(self, draft: TouchpointDraft) -> Touchpoint:
        self._require_refs(draft.contact_id, draft.application_id, draft.resume_id)
        return self._touchpoints.add(draft)

    def update_touchpoint(self, touchpoint_id: TouchpointId, patch: TouchpointPatch) -> Touchpoint:
        current = self._touchpoints.get(touchpoint_id)
        if current is None:
            raise TouchpointNotFoundError(f"touchpoint {touchpoint_id} not found")
        merged = self._merged(current, patch)
        self._validate_merged(merged, changed=patch)
        updated = self._touchpoints.update(touchpoint_id, patch)
        if updated is None:
            raise TouchpointNotFoundError(f"touchpoint {touchpoint_id} not found")
        return updated

    def delete_touchpoint(self, touchpoint_id: TouchpointId) -> None:
        if not self._touchpoints.delete(touchpoint_id):
            raise TouchpointNotFoundError(f"touchpoint {touchpoint_id} not found")

    def calendar_items(self, start: datetime, end: datetime) -> list[CalendarItem]:
        """Render touchpoints overlapping ``[start, end)`` as calendar items.

        Timed rows (``occurred_at`` set) become timed VEVENTs; date-only rows
        become all-day VEVENTs on ``occurred_on``.
        """
        rows = self._touchpoints.list_in_range(start, end, limit=CALENDAR_ROW_LIMIT)
        return [self._calendar_item(i) for i in rows]

    def _calendar_item(self, touchpoint: Touchpoint) -> CalendarItem:
        kind_label = touchpoint.kind.value.replace("_", " ").capitalize()
        subject = touchpoint.role or touchpoint.company or self._contact_name(touchpoint.contact_id)
        summary = f"{kind_label}: {subject}" if subject else f"{kind_label}"
        dtstart, all_day = self._calendar_window(touchpoint)
        return CalendarItem(
            uid=f"touchpoint-{int(touchpoint.id)}@job-tracker",
            summary=summary,
            description=self._calendar_description(touchpoint),
            dtstart=dtstart,
            last_modified=touchpoint.updated_at,
            all_day=all_day,
        )

    @staticmethod
    def _calendar_window(touchpoint: Touchpoint) -> tuple[datetime, bool]:
        """Timed rows keep ``occurred_at``; date-only rows span ``occurred_on``."""
        if touchpoint.occurred_at is not None:
            return touchpoint.occurred_at, False
        return datetime.combine(touchpoint.occurred_on, time.min, tzinfo=UTC), True

    @staticmethod
    def _calendar_description(touchpoint: Touchpoint) -> str:
        parts = [f"Kind: {touchpoint.kind.value}"]
        if touchpoint.channel is not None:
            parts.append(f"Channel: {touchpoint.channel.value}")
        if touchpoint.outcome is not None:
            parts.append(f"Outcome: {touchpoint.outcome.value}")
        if touchpoint.company and touchpoint.role:
            parts.append(f"{touchpoint.role} @ {touchpoint.company}")
        if touchpoint.notes:
            parts.append(touchpoint.notes)
        return "\n".join(parts)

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
                "resume_id must reference a resume of the touchpoint's application"
            )

    @staticmethod
    def _pick[T](new: T | None, current: T | None, *, clear: bool) -> T | None:
        if clear:
            return None
        return current if new is None else new

    def _merged(self, current: Touchpoint, patch: TouchpointPatch) -> _MergedState:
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

    def _validate_changed_refs(self, changed: TouchpointPatch) -> None:
        """Refs explicitly (re)set by the patch must exist."""
        if changed.contact_id is not None and self._contacts.get(changed.contact_id) is None:
            raise ContactNotFoundError(f"contact {changed.contact_id} not found")
        if (
            changed.application_id is not None
            and self._applications.get(changed.application_id) is None
        ):
            raise ApplicationNotFoundError(f"application {changed.application_id} not found")

    def _validate_merged(self, merged: _MergedState, *, changed: TouchpointPatch) -> None:
        """Validate the post-patch state: refs that were (re)set must exist and
        stay consistent; the salary triple must remain coherent."""
        self._validate_changed_refs(changed)
        resume_changed = changed.resume_id is not None or changed.clear_resume_id
        application_changed = changed.application_id is not None or changed.clear_application_id
        if merged.resume_id is not None and (resume_changed or application_changed):
            self._require_resume(merged.resume_id, merged.application_id)
        validate_salary_expectation(merged.salary_min, merged.salary_max, merged.salary_currency)
