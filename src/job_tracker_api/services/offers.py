"""Offer service: compensation records with single-accept invariant."""

from __future__ import annotations

from job_tracker_api.domain.applications import (
    ApplicationNotFoundError,
    ApplicationRepository,
)
from job_tracker_api.domain.job_types import _validate_salary
from job_tracker_api.domain.offers import (
    Offer,
    OfferConflictError,
    OfferDraft,
    OfferNotFoundError,
    OfferPatch,
    OfferRepository,
    OfferStatus,
)
from job_tracker_api.domain.validation import ApplicationId, OfferId


class OfferService:
    """Offer CRUD; at most one ``accepted`` offer per application."""

    def __init__(self, offers: OfferRepository, applications: ApplicationRepository) -> None:
        self._offers = offers
        self._applications = applications

    def list_for_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        self._require_application(application_id)
        return self._offers.list_by_application(application_id, limit=limit, offset=offset)

    def list_all(
        self, *, status: OfferStatus | None, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        return self._offers.list_all(status=status, limit=limit, offset=offset)

    def get_offer(self, offer_id: OfferId) -> Offer:
        offer = self._offers.get(offer_id)
        if offer is None:
            raise OfferNotFoundError(f"offer {offer_id} not found")
        return offer

    def create_offer(self, draft: OfferDraft) -> Offer:
        self._require_application(draft.application_id)
        if draft.status == OfferStatus.ACCEPTED and self._offers.has_accepted(draft.application_id):
            raise OfferConflictError("application already has an accepted offer")
        return self._offers.add(draft)

    def update_offer(self, offer_id: OfferId, patch: OfferPatch) -> Offer:
        existing = self.get_offer(offer_id)
        merged = self._merge(existing, patch)
        _validate_salary(merged.salary_min, merged.salary_max)
        if merged.status == OfferStatus.ACCEPTED and self._offers.has_accepted(
            existing.application_id, exclude=offer_id
        ):
            raise OfferConflictError("application already has an accepted offer")
        updated = self._offers.update(offer_id, patch)
        if updated is None:
            raise OfferNotFoundError(f"offer {offer_id} not found")
        return updated

    def delete_offer(self, offer_id: OfferId) -> None:
        if not self._offers.delete(offer_id):
            raise OfferNotFoundError(f"offer {offer_id} not found")

    @staticmethod
    def _merge(existing: Offer, patch: OfferPatch) -> Offer:
        def pick[T](value: T | None, current: T | None, clear: bool) -> T | None:
            if clear:
                return None
            return current if value is None else value

        return Offer(
            id=existing.id,
            application_id=existing.application_id,
            currency=existing.currency if patch.currency is None else patch.currency,
            salary_min=pick(patch.salary_min, existing.salary_min, patch.clear_salary_min),
            salary_max=pick(patch.salary_max, existing.salary_max, patch.clear_salary_max),
            equity_notes=pick(patch.equity_notes, existing.equity_notes, patch.clear_equity_notes),
            benefits_notes=pick(
                patch.benefits_notes, existing.benefits_notes, patch.clear_benefits_notes
            ),
            status=existing.status if patch.status is None else patch.status,
            decided_at=pick(patch.decided_at, existing.decided_at, patch.clear_decided_at),
            notes=pick(patch.notes, existing.notes, patch.clear_notes),
            created_at=existing.created_at,
            updated_at=existing.updated_at,
        )

    def _require_application(self, application_id: ApplicationId) -> None:
        if self._applications.get(application_id) is None:
            raise ApplicationNotFoundError(f"application {application_id} not found")
