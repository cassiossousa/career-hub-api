"""Unit tests for OfferService."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.applications import (
    ApplicationDraft,
    ApplicationNotFoundError,
)
from job_tracker_api.domain.offers import (
    OfferConflictError,
    OfferDraft,
    OfferNotFoundError,
    OfferPatch,
    OfferStatus,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    DomainValidationError,
    JobId,
    PortfolioId,
)
from job_tracker_api.services.offers import OfferService
from tests.support.fakes import FakeApplicationRepository, FakeOfferRepository


def _service() -> tuple[OfferService, FakeOfferRepository, FakeApplicationRepository]:
    offers = FakeOfferRepository()
    apps = FakeApplicationRepository()
    return OfferService(offers, apps), offers, apps


def _application(apps: FakeApplicationRepository) -> ApplicationId:
    return apps.add(ApplicationDraft(job_id=JobId(1)), PortfolioId(1)).id


def _draft(
    app_id: ApplicationId,
    *,
    status: OfferStatus = OfferStatus.RECEIVED,
    salary_min: int | None = None,
) -> OfferDraft:
    return OfferDraft(application_id=app_id, currency="BRL", status=status, salary_min=salary_min)


class TestOfferCrud:
    def test_create_get_update_delete(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        offer = service.create_offer(_draft(app_id, salary_min=100_000))
        assert offer.status == OfferStatus.RECEIVED

        fetched = service.get_offer(offer.id)
        assert fetched.salary_min == 100_000

        updated = service.update_offer(
            offer.id, OfferPatch(salary_max=150_000, clear_salary_min=True)
        )
        assert updated.salary_min is None
        assert updated.salary_max == 150_000

        service.delete_offer(offer.id)
        with pytest.raises(OfferNotFoundError):
            service.get_offer(offer.id)

    def test_create_requires_application(self) -> None:
        service, _, _ = _service()
        with pytest.raises(ApplicationNotFoundError):
            service.create_offer(_draft(ApplicationId(999)))

    def test_update_rejects_invalid_merged_salary(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        offer = service.create_offer(_draft(app_id, salary_min=50_000))
        with pytest.raises(DomainValidationError):
            service.update_offer(offer.id, OfferPatch(salary_max=10_000))


class TestSingleAccept:
    def test_second_accept_conflicts(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))
        with pytest.raises(OfferConflictError):
            service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))

    def test_patch_to_accepted_conflicts(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        first = service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))
        second = service.create_offer(_draft(app_id))
        with pytest.raises(OfferConflictError):
            service.update_offer(second.id, OfferPatch(status=OfferStatus.ACCEPTED))
        # Re-accepting the already-accepted offer itself is fine
        again = service.update_offer(first.id, OfferPatch(notes="still good"))
        assert again.status == OfferStatus.ACCEPTED

    def test_decline_then_accept_allowed(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        first = service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))
        service.update_offer(first.id, OfferPatch(status=OfferStatus.DECLINED))
        second = service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))
        assert second.status == OfferStatus.ACCEPTED

    def test_list_all_status_filter(self) -> None:
        service, _, apps = _service()
        app_id = _application(apps)
        service.create_offer(_draft(app_id, status=OfferStatus.ACCEPTED))
        service.create_offer(_draft(app_id, status=OfferStatus.RECEIVED))
        accepted, total = service.list_all(status=OfferStatus.ACCEPTED, limit=10, offset=0)
        assert total == 1
        assert accepted[0].status == OfferStatus.ACCEPTED
