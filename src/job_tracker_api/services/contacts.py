"""Contact service: directory CRUD + application links."""

from __future__ import annotations

from job_tracker_api.domain.applications import ApplicationNotFoundError, ApplicationRepository
from job_tracker_api.domain.contacts import (
    ApplicationContactRepository,
    Contact,
    ContactAlreadyLinkedError,
    ContactDraft,
    ContactNotFoundError,
    ContactPatch,
    ContactRepository,
)
from job_tracker_api.domain.validation import ApplicationId, ContactId


class ContactService:
    """Contact directory plus per-application links."""

    def __init__(
        self,
        contacts: ContactRepository,
        links: ApplicationContactRepository,
        applications: ApplicationRepository,
    ) -> None:
        self._contacts = contacts
        self._links = links
        self._applications = applications

    def list_contacts(self, *, limit: int, offset: int) -> tuple[list[Contact], int]:
        return self._contacts.list_all(limit=limit, offset=offset)

    def get_contact(self, contact_id: ContactId) -> Contact:
        contact = self._contacts.get(contact_id)
        if contact is None:
            raise ContactNotFoundError(f"contact {contact_id} not found")
        return contact

    def create_contact(self, draft: ContactDraft) -> Contact:
        return self._contacts.add(draft)

    def update_contact(self, contact_id: ContactId, patch: ContactPatch) -> Contact:
        updated = self._contacts.update(contact_id, patch)
        if updated is None:
            raise ContactNotFoundError(f"contact {contact_id} not found")
        return updated

    def delete_contact(self, contact_id: ContactId) -> None:
        if not self._contacts.delete(contact_id):
            raise ContactNotFoundError(f"contact {contact_id} not found")

    def list_for_application(self, application_id: ApplicationId) -> list[tuple[Contact, bool]]:
        self._require_application(application_id)
        return self._links.list_for_application(application_id)

    def attach(
        self, application_id: ApplicationId, contact_id: ContactId, *, primary: bool
    ) -> None:
        self._require_application(application_id)
        if self._contacts.get(contact_id) is None:
            raise ContactNotFoundError(f"contact {contact_id} not found")
        if self._links.is_linked(application_id, contact_id):
            raise ContactAlreadyLinkedError("contact is already linked to this application")
        self._links.attach(application_id, contact_id, primary=primary)

    def detach(self, application_id: ApplicationId, contact_id: ContactId) -> None:
        self._require_application(application_id)
        if not self._links.detach(application_id, contact_id):
            raise ContactNotFoundError("contact is not linked to this application")

    def _require_application(self, application_id: ApplicationId) -> None:
        if self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
