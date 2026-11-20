"""In-memory ContactRepository + ApplicationContactRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.contacts import (
    Contact,
    ContactDraft,
    ContactPatch,
)
from job_tracker_api.domain.validation import ApplicationId, ContactId
from tests.support.fakes.builders import NOW


class FakeContactRepository:
    def __init__(self) -> None:
        self.contacts: list[Contact] = []
        self.links: dict[tuple[int, int], bool] = {}
        self._next_id = 1

    def list_all(self, *, limit: int, offset: int) -> tuple[list[Contact], int]:
        rows = sorted(self.contacts, key=lambda c: (c.name, c.id))
        return rows[offset : offset + limit], len(rows)

    def get(self, contact_id: ContactId) -> Contact | None:
        return next((c for c in self.contacts if c.id == contact_id), None)

    def add(self, draft: ContactDraft) -> Contact:
        self._next_id += 1
        contact = Contact(
            id=ContactId(self._next_id),
            name=draft.name,
            role=draft.role,
            email=draft.email,
            phone=draft.phone,
            linkedin_url=draft.linkedin_url,
            company=draft.company,
            notes=draft.notes,
            created_at=NOW,
            updated_at=NOW,
        )
        self.contacts.append(contact)
        return contact

    def update(self, contact_id: ContactId, patch: ContactPatch) -> Contact | None:
        contact = self.get(contact_id)
        if contact is None:
            return None
        updated = replace(
            contact,
            name=contact.name if patch.name is None else patch.name,
            role=None if patch.clear_role else (contact.role if patch.role is None else patch.role),
            email=(
                None
                if patch.clear_email
                else (contact.email if patch.email is None else patch.email)
            ),
            phone=(
                None
                if patch.clear_phone
                else (contact.phone if patch.phone is None else patch.phone)
            ),
            linkedin_url=(
                None
                if patch.clear_linkedin_url
                else (contact.linkedin_url if patch.linkedin_url is None else patch.linkedin_url)
            ),
            company=(
                None
                if patch.clear_company
                else (contact.company if patch.company is None else patch.company)
            ),
            notes=(
                None
                if patch.clear_notes
                else (contact.notes if patch.notes is None else patch.notes)
            ),
            updated_at=NOW,
        )
        self.contacts = [updated if c.id == contact_id else c for c in self.contacts]
        return updated

    def delete(self, contact_id: ContactId) -> bool:
        before = len(self.contacts)
        self.contacts = [c for c in self.contacts if c.id != contact_id]
        self.links = {
            key: primary for key, primary in self.links.items() if key[1] != int(contact_id)
        }
        return len(self.contacts) < before

    def list_for_application(self, application_id: ApplicationId) -> list[tuple[Contact, bool]]:
        rows = []
        for contact in self.contacts:
            key = (int(application_id), int(contact.id))
            if key in self.links:
                rows.append((contact, self.links[key]))
        rows.sort(key=lambda pair: (not pair[1], pair[0].name, pair[0].id))
        return rows

    def attach(
        self, application_id: ApplicationId, contact_id: ContactId, *, primary: bool
    ) -> None:
        app_id = int(application_id)
        if primary:
            self.links = {
                key: False if key[0] == app_id else value for key, value in self.links.items()
            }
        self.links[(app_id, int(contact_id))] = primary

    def detach(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        key = (int(application_id), int(contact_id))
        if key not in self.links:
            return False
        del self.links[key]
        return True

    def is_linked(self, application_id: ApplicationId, contact_id: ContactId) -> bool:
        return (int(application_id), int(contact_id)) in self.links
