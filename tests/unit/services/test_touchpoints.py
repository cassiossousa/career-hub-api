"""Unit tests for TouchpointService."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import ApplicationNotFoundError
from job_tracker_api.domain.contacts import ContactDraft, ContactNotFoundError
from job_tracker_api.domain.resumes import ResumeNotFoundError
from job_tracker_api.domain.touchpoint_patch import TouchpointPatch
from job_tracker_api.domain.touchpoints import (
    TouchpointDraft,
    TouchpointKind,
    TouchpointNotFoundError,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    ResumeId,
    TouchpointId,
)
from tests.support.fakes import resume_content

from .touchpoints_helpers import ON, _application, _service


class TestTouchpointCrud:
    def test_create_get_update_delete(self) -> None:
        service, _, _, _, _ = _service()
        created = service.create_touchpoint(
            TouchpointDraft(
                occurred_on=ON,
                kind=TouchpointKind.INTERVIEW,
                company="Acme",
                role="Backend Engineer",
                salary_min=100_000,
                salary_currency="BRL",
            )
        )
        assert created.id is not None
        assert created.company == "Acme"

        fetched = service.get_touchpoint(created.id)
        assert fetched.role == "Backend Engineer"

        updated = service.update_touchpoint(
            created.id, TouchpointPatch(company="Acme Corp", clear_role=True)
        )
        assert updated.company == "Acme Corp"
        assert updated.role is None

        service.delete_touchpoint(created.id)
        with pytest.raises(TouchpointNotFoundError):
            service.get_touchpoint(created.id)

    def test_get_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(TouchpointNotFoundError):
            service.get_touchpoint(TouchpointId(999))

    def test_update_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(TouchpointNotFoundError):
            service.update_touchpoint(TouchpointId(999), TouchpointPatch(company="X"))

    def test_delete_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(TouchpointNotFoundError):
            service.delete_touchpoint(TouchpointId(999))


class TestReferentialValidation:
    def test_create_with_unknown_refs_raises(self) -> None:
        service, _, contacts, apps, _ = _service()
        contact = contacts.add(ContactDraft(name="Jane"))
        app_id = _application(apps)

        service.create_touchpoint(
            TouchpointDraft(occurred_on=ON, contact_id=contact.id, application_id=app_id)
        )

        with pytest.raises(ContactNotFoundError):
            service.create_touchpoint(TouchpointDraft(occurred_on=ON, contact_id=ContactId(999)))
        with pytest.raises(ApplicationNotFoundError):
            service.create_touchpoint(
                TouchpointDraft(occurred_on=ON, application_id=ApplicationId(999))
            )

    def test_resume_id_requires_linked_application(self) -> None:
        service, _, _, apps, resumes = _service()
        app_id = _application(apps)
        resume = resumes.upsert_for_application(app_id, resume_content(), submitted=False)

        with pytest.raises(DomainValidationError, match="application"):
            service.create_touchpoint(TouchpointDraft(occurred_on=ON, resume_id=resume.id))

        created = service.create_touchpoint(
            TouchpointDraft(occurred_on=ON, application_id=app_id, resume_id=resume.id)
        )
        assert created.resume_id == resume.id

    def test_resume_id_must_belong_to_linked_application(self) -> None:
        service, _, _, apps, resumes = _service()
        app_a = _application(apps)
        app_b = _application(apps, job_id=2)
        resume_a = resumes.upsert_for_application(app_a, resume_content(), submitted=False)

        with pytest.raises(DomainValidationError, match="resume_id"):
            service.create_touchpoint(
                TouchpointDraft(occurred_on=ON, application_id=app_b, resume_id=resume_a.id)
            )

    def test_unknown_resume_raises(self) -> None:
        service, _, _, apps, _ = _service()
        app_id = _application(apps)
        with pytest.raises(ResumeNotFoundError):
            service.create_touchpoint(
                TouchpointDraft(occurred_on=ON, application_id=app_id, resume_id=ResumeId(999))
            )


class TestMergedStateValidation:
    def test_patch_salary_needs_merged_currency(self) -> None:
        service, _, _, _, _ = _service()
        created = service.create_touchpoint(TouchpointDraft(occurred_on=ON))

        # stored row has no currency: adding a bound must fail
        with pytest.raises(DomainValidationError, match="salary_currency"):
            service.update_touchpoint(created.id, TouchpointPatch(salary_min=50_000))

        # with currency present, bounds are fine; clearing currency then fails
        service.update_touchpoint(
            created.id,
            TouchpointPatch(salary_min=50_000, salary_currency="USD"),
        )
        with pytest.raises(DomainValidationError, match="salary_currency"):
            service.update_touchpoint(created.id, TouchpointPatch(clear_salary_currency=True))

    def test_patch_application_id_breaks_resume_link(self) -> None:
        service, _, _, apps, resumes = _service()
        app_a = _application(apps)
        app_b = _application(apps, job_id=2)
        resume_a = resumes.upsert_for_application(app_a, resume_content(), submitted=False)
        created = service.create_touchpoint(
            TouchpointDraft(occurred_on=ON, application_id=app_a, resume_id=resume_a.id)
        )

        with pytest.raises(DomainValidationError, match="resume_id"):
            service.update_touchpoint(created.id, TouchpointPatch(application_id=app_b))

    def test_patch_new_refs_validated(self) -> None:
        service, _, contacts, apps, _ = _service()
        created = service.create_touchpoint(TouchpointDraft(occurred_on=ON))

        with pytest.raises(ContactNotFoundError):
            service.update_touchpoint(created.id, TouchpointPatch(contact_id=ContactId(999)))
        app_id = _application(apps)
        contact = contacts.add(ContactDraft(name="C"))
        updated = service.update_touchpoint(
            created.id,
            TouchpointPatch(contact_id=contact.id, application_id=app_id),
        )
        assert updated.contact_id == contact.id
        assert updated.application_id == app_id
