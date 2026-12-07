"""Unit tests for InteractionService."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
)
from job_tracker_api.domain.contacts import ContactDraft, ContactNotFoundError
from job_tracker_api.domain.interactions import (
    InteractionDraft,
    InteractionKind,
    InteractionNotFoundError,
    InteractionPatch,
    InteractionQuery,
)
from job_tracker_api.domain.resumes import ResumeNotFoundError
from job_tracker_api.domain.validation import (
    ApplicationId,
    ContactId,
    DomainValidationError,
    InteractionId,
    JobId,
    PortfolioId,
    ResumeId,
)
from job_tracker_api.services.interactions import InteractionService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeContactRepository,
    FakeInteractionRepository,
    FakeResumeRepository,
    resume_content,
)

ON = date(2026, 1, 10)


def _service() -> tuple[
    InteractionService,
    FakeInteractionRepository,
    FakeContactRepository,
    FakeApplicationRepository,
    FakeResumeRepository,
]:
    interactions = FakeInteractionRepository()
    contacts = FakeContactRepository()
    apps = FakeApplicationRepository()
    resumes = FakeResumeRepository()
    service = InteractionService(interactions, contacts, apps, resumes)
    return service, interactions, contacts, apps, resumes


def _application(apps: FakeApplicationRepository, job_id: int = 1) -> ApplicationId:
    return apps.add(ApplicationDraft(job_id=JobId(job_id)), PortfolioId(1)).id


class TestInteractionCrud:
    def test_create_get_update_delete(self) -> None:
        service, _, _, _, _ = _service()
        created = service.create_interaction(
            InteractionDraft(
                occurred_on=ON,
                kind=InteractionKind.INTERVIEW,
                company="Acme",
                role="Backend Engineer",
                salary_min=100_000,
                salary_currency="BRL",
            )
        )
        assert created.id is not None
        assert created.company == "Acme"

        fetched = service.get_interaction(created.id)
        assert fetched.role == "Backend Engineer"

        updated = service.update_interaction(
            created.id, InteractionPatch(company="Acme Corp", clear_role=True)
        )
        assert updated.company == "Acme Corp"
        assert updated.role is None

        service.delete_interaction(created.id)
        with pytest.raises(InteractionNotFoundError):
            service.get_interaction(created.id)

    def test_get_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(InteractionNotFoundError):
            service.get_interaction(InteractionId(999))

    def test_update_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(InteractionNotFoundError):
            service.update_interaction(InteractionId(999), InteractionPatch(company="X"))

    def test_delete_missing_raises(self) -> None:
        service, _, _, _, _ = _service()
        with pytest.raises(InteractionNotFoundError):
            service.delete_interaction(InteractionId(999))


class TestReferentialValidation:
    def test_create_with_unknown_refs_raises(self) -> None:
        service, _, contacts, apps, _ = _service()
        contact = contacts.add(ContactDraft(name="Jane"))
        app_id = _application(apps)

        service.create_interaction(
            InteractionDraft(occurred_on=ON, contact_id=contact.id, application_id=app_id)
        )

        with pytest.raises(ContactNotFoundError):
            service.create_interaction(InteractionDraft(occurred_on=ON, contact_id=ContactId(999)))
        with pytest.raises(ApplicationNotFoundError):
            service.create_interaction(
                InteractionDraft(occurred_on=ON, application_id=ApplicationId(999))
            )

    def test_resume_id_requires_linked_application(self) -> None:
        service, _, _, apps, resumes = _service()
        app_id = _application(apps)
        resume = resumes.upsert_for_application(app_id, resume_content(), submitted=False)

        with pytest.raises(DomainValidationError, match="application"):
            service.create_interaction(InteractionDraft(occurred_on=ON, resume_id=resume.id))

        created = service.create_interaction(
            InteractionDraft(occurred_on=ON, application_id=app_id, resume_id=resume.id)
        )
        assert created.resume_id == resume.id

    def test_resume_id_must_belong_to_linked_application(self) -> None:
        service, _, _, apps, resumes = _service()
        app_a = _application(apps)
        app_b = _application(apps, job_id=2)
        resume_a = resumes.upsert_for_application(app_a, resume_content(), submitted=False)

        with pytest.raises(DomainValidationError, match="resume_id"):
            service.create_interaction(
                InteractionDraft(occurred_on=ON, application_id=app_b, resume_id=resume_a.id)
            )

    def test_unknown_resume_raises(self) -> None:
        service, _, _, apps, _ = _service()
        app_id = _application(apps)
        with pytest.raises(ResumeNotFoundError):
            service.create_interaction(
                InteractionDraft(occurred_on=ON, application_id=app_id, resume_id=ResumeId(999))
            )


class TestMergedStateValidation:
    def test_patch_salary_needs_merged_currency(self) -> None:
        service, _, _, _, _ = _service()
        created = service.create_interaction(InteractionDraft(occurred_on=ON))

        # stored row has no currency: adding a bound must fail
        with pytest.raises(DomainValidationError, match="salary_currency"):
            service.update_interaction(created.id, InteractionPatch(salary_min=50_000))

        # with currency present, bounds are fine; clearing currency then fails
        service.update_interaction(
            created.id,
            InteractionPatch(salary_min=50_000, salary_currency="USD"),
        )
        with pytest.raises(DomainValidationError, match="salary_currency"):
            service.update_interaction(created.id, InteractionPatch(clear_salary_currency=True))

    def test_patch_application_id_breaks_resume_link(self) -> None:
        service, _, _, apps, resumes = _service()
        app_a = _application(apps)
        app_b = _application(apps, job_id=2)
        resume_a = resumes.upsert_for_application(app_a, resume_content(), submitted=False)
        created = service.create_interaction(
            InteractionDraft(occurred_on=ON, application_id=app_a, resume_id=resume_a.id)
        )

        with pytest.raises(DomainValidationError, match="resume_id"):
            service.update_interaction(created.id, InteractionPatch(application_id=app_b))

    def test_patch_new_refs_validated(self) -> None:
        service, _, contacts, apps, _ = _service()
        created = service.create_interaction(InteractionDraft(occurred_on=ON))

        with pytest.raises(ContactNotFoundError):
            service.update_interaction(created.id, InteractionPatch(contact_id=ContactId(999)))
        app_id = _application(apps)
        contact = contacts.add(ContactDraft(name="C"))
        updated = service.update_interaction(
            created.id,
            InteractionPatch(contact_id=contact.id, application_id=app_id),
        )
        assert updated.contact_id == contact.id
        assert updated.application_id == app_id


class TestCalendarItems:
    def test_timed_and_all_day_items(self) -> None:
        service, _, contacts, _, _ = _service()
        contact = contacts.add(ContactDraft(name="Jane Doe"))
        timed = service.create_interaction(
            InteractionDraft(
                occurred_on=ON,
                occurred_at=datetime(2026, 1, 10, 14, 30, tzinfo=UTC),
                kind=InteractionKind.INTERVIEW,
                role="Backend Engineer",
                company="Acme",
            )
        )
        all_day = service.create_interaction(
            InteractionDraft(
                occurred_on=date(2026, 1, 12),
                kind=InteractionKind.CONVERSATION,
                contact_id=contact.id,
            )
        )

        items = service.calendar_items(
            datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
        )
        assert len(items) == 2
        by_uid = {i.uid: i for i in items}

        timed_item = by_uid[f"interaction-{int(timed.id)}@job-tracker"]
        assert timed_item.all_day is False
        assert timed_item.dtstart == datetime(2026, 1, 10, 14, 30, tzinfo=UTC)
        assert timed_item.summary == "Interview: Backend Engineer"

        day_item = by_uid[f"interaction-{int(all_day.id)}@job-tracker"]
        assert day_item.all_day is True
        assert day_item.dtstart.date() == date(2026, 1, 12)
        assert day_item.summary == "Conversation: Jane Doe"

    def test_out_of_range_excluded(self) -> None:
        service, _, _, _, _ = _service()
        service.create_interaction(InteractionDraft(occurred_on=ON))
        items = service.calendar_items(
            datetime(2026, 3, 1, tzinfo=UTC), datetime(2026, 4, 1, tzinfo=UTC)
        )
        assert items == []


class TestListAndRange:
    def test_list_filters(self) -> None:
        service, _, _, apps, _ = _service()
        app_id = _application(apps)
        service.create_interaction(
            InteractionDraft(occurred_on=ON, kind=InteractionKind.INTERVIEW, application_id=app_id)
        )
        service.create_interaction(
            InteractionDraft(occurred_on=date(2026, 1, 11), kind=InteractionKind.CONVERSATION)
        )

        page, total = service.list_interactions(InteractionQuery(kind=InteractionKind.INTERVIEW))
        assert total == 1
        assert page[0].application_id == app_id

        page, total = service.list_interactions(
            InteractionQuery(application_id=app_id, occurred_from=date(2026, 1, 1))
        )
        assert total == 1
