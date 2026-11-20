"""Contact + application-contact link persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.contacts import (
    Contact,
    ContactDraft,
    ContactPatch,
)
from job_tracker_api.domain.validation import ApplicationId, ContactId
from job_tracker_api.infrastructure.models import (
    ApplicationContactModel,
    ContactModel,
)
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyContactRepository:
    """Contact directory + application link persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_all(self, *, limit: int, offset: int) -> tuple[list[Contact], int]:
        total = self._session.scalar(select(func.count()).select_from(ContactModel))
        stmt = (
            select(ContactModel)
            .order_by(ContactModel.name.asc(), ContactModel.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, contact_id: ContactId) -> Contact | None:
        row = self._session.get(ContactModel, int(contact_id))
        return self._to_domain(row) if row is not None else None

    def add(self, draft: ContactDraft) -> Contact:
        model = ContactModel(
            name=draft.name,
            role=draft.role,
            email=draft.email,
            phone=draft.phone,
            linkedin_url=draft.linkedin_url,
            company=draft.company,
            notes=draft.notes,
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    def update(self, contact_id: ContactId, patch: ContactPatch) -> Contact | None:
        model = self._session.get(ContactModel, int(contact_id))
        if model is None:
            return None
        if patch.name is not None:
            model.name = patch.name
        for attr, clear, value in (
            ("role", patch.clear_role, patch.role),
            ("email", patch.clear_email, patch.email),
            ("phone", patch.clear_phone, patch.phone),
            ("linkedin_url", patch.clear_linkedin_url, patch.linkedin_url),
            ("company", patch.clear_company, patch.company),
            ("notes", patch.clear_notes, patch.notes),
        ):
            if clear:
                setattr(model, attr, None)
            elif value is not None:
                setattr(model, attr, value)
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    def delete(self, contact_id: ContactId) -> bool:
        model = self._session.get(ContactModel, int(contact_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @retry_read
    def list_for_application(self, application_id: ApplicationId) -> list[tuple[Contact, bool]]:
        stmt = (
            select(ContactModel, ApplicationContactModel.is_primary)
            .join(
                ApplicationContactModel,
                ApplicationContactModel.contact_id == ContactModel.id,
            )
            .where(ApplicationContactModel.application_id == int(application_id))
            .order_by(ApplicationContactModel.is_primary.desc(), ContactModel.name.asc())
        )
        rows = self._session.execute(stmt).all()
        return [(self._to_domain(contact), bool(is_primary)) for contact, is_primary in rows]

    def attach(
        self, application_id: ApplicationId, contact_id: ContactId, *, primary: bool
    ) -> None:
        if primary:
            for link in self._session.scalars(
                select(ApplicationContactModel)
                .where(
                    ApplicationContactModel.application_id == int(application_id),
                    ApplicationContactModel.is_primary.is_(True),
                )
                .with_for_update()
            ):
                link.is_primary = False
        self._session.add(
            ApplicationContactModel(
                application_id=int(application_id),
                contact_id=int(contact_id),
                is_primary=primary,
            )
        )
        self._session.flush()

    def detach(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        link = self._session.get(ApplicationContactModel, (int(application_id), int(contact_id)))
        if link is None:
            return False
        self._session.delete(link)
        self._session.flush()
        return True

    @retry_read
    def is_linked(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        return (
            self._session.get(ApplicationContactModel, (int(application_id), int(contact_id)))
            is not None
        )

    @staticmethod
    def _to_domain(model: ContactModel) -> Contact:
        return Contact(
            id=ContactId(model.id),
            name=model.name,
            role=model.role,
            email=model.email,
            phone=model.phone,
            linkedin_url=model.linkedin_url,
            company=model.company,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
