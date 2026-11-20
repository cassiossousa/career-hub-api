"""Unit tests for ContactService."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
)
from job_tracker_api.domain.contacts import (
    ContactAlreadyLinkedError,
    ContactDraft,
    ContactNotFoundError,
    ContactPatch,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    JobId,
    PortfolioId,
)
from job_tracker_api.services.contacts import ContactService
from tests.support.fakes import FakeApplicationRepository, FakeContactRepository


def _service() -> tuple[ContactService, FakeContactRepository, FakeApplicationRepository]:
    contacts = FakeContactRepository()
    apps = FakeApplicationRepository()
    return ContactService(contacts, contacts, apps), contacts, apps


def _application(apps: FakeApplicationRepository) -> ApplicationId:
    app = apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1))
    return app.id


class TestContactCrud:
    def test_create_get_update_delete(self) -> None:
        service, _, _ = _service()
        contact = service.create_contact(ContactDraft(name="Jane", email="j@a.com"))
        assert contact.name == "Jane"

        fetched = service.get_contact(contact.id)
        assert fetched.email == "j@a.com"

        updated = service.update_contact(contact.id, ContactPatch(name="Janet", clear_email=True))
        assert updated.name == "Janet"
        assert updated.email is None

        service.delete_contact(contact.id)
        with pytest.raises(ContactNotFoundError):
            service.get_contact(contact.id)

    def test_get_missing_raises(self) -> None:
        service, _, _ = _service()
        with pytest.raises(ContactNotFoundError):
            service.get_contact(ContactId(999))


class TestApplicationLinks:
    def test_attach_list_detach(self) -> None:
        service, _contacts, apps = _service()
        app_id = _application(apps)
        contact = service.create_contact(ContactDraft(name="Recruiter"))

        service.attach(app_id, contact.id, primary=True)
        pairs = service.list_for_application(app_id)
        assert len(pairs) == 1
        assert pairs[0][0].id == contact.id
        assert pairs[0][1] is True

        service.detach(app_id, contact.id)
        assert service.list_for_application(app_id) == []

    def test_attach_requires_existing_application_and_contact(self) -> None:
        service, _contacts, apps = _service()
        app_id = _application(apps)
        contact = service.create_contact(ContactDraft(name="C"))

        with pytest.raises(ApplicationNotFoundError):
            service.attach(ApplicationId(999), contact.id, primary=False)
        with pytest.raises(ContactNotFoundError):
            service.attach(app_id, ContactId(999), primary=False)

    def test_duplicate_attach_conflicts(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        contact = service.create_contact(ContactDraft(name="C"))
        service.attach(app_id, contact.id, primary=False)
        with pytest.raises(ContactAlreadyLinkedError):
            service.attach(app_id, contact.id, primary=False)

    def test_primary_demotes_previous(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        first = service.create_contact(ContactDraft(name="A"))
        second = service.create_contact(ContactDraft(name="B"))
        service.attach(app_id, first.id, primary=True)
        service.attach(app_id, second.id, primary=True)
        pairs = {contact.id: primary for contact, primary in service.list_for_application(app_id)}
        assert pairs[first.id] is False
        assert pairs[second.id] is True

    def test_detach_unlinked_raises(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        contact = service.create_contact(ContactDraft(name="C"))
        with pytest.raises(ContactNotFoundError):
            service.detach(app_id, contact.id)
