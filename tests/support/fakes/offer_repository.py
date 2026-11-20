"""In-memory OfferRepository."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.offers import (
    Offer,
    OfferDraft,
    OfferPatch,
    OfferStatus,
)
from job_tracker_api.domain.validation import ApplicationId, OfferId
from tests.support.fakes.builders import NOW


class FakeOfferRepository:
    def __init__(self) -> None:
        self.offers: list[Offer] = []
        self._next_id = 1

    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        rows = [o for o in self.offers if o.application_id == application_id]
        rows.sort(key=lambda o: (o.created_at, o.id), reverse=True)
        return rows[offset : offset + limit], len(rows)

    def list_all(
        self, *, status: OfferStatus | None, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        rows = [o for o in self.offers if status is None or o.status == status]
        rows.sort(key=lambda o: (o.created_at, o.id), reverse=True)
        return rows[offset : offset + limit], len(rows)

    def get(self, offer_id: OfferId) -> Offer | None:
        return next((o for o in self.offers if o.id == offer_id), None)

    def has_accepted(
        self, application_id: ApplicationId, *, exclude: OfferId | None = None
    ) -> bool:
        return any(
            o.application_id == application_id
            and o.status == OfferStatus.ACCEPTED
            and (exclude is None or o.id != exclude)
            for o in self.offers
        )

    def add(self, draft: OfferDraft) -> Offer:
        self._next_id += 1
        offer = Offer(
            id=OfferId(self._next_id),
            application_id=draft.application_id,
            currency=draft.currency,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            equity_notes=draft.equity_notes,
            benefits_notes=draft.benefits_notes,
            status=draft.status,
            decided_at=draft.decided_at,
            notes=draft.notes,
            created_at=NOW,
            updated_at=NOW,
        )
        self.offers.append(offer)
        return offer

    def update(self, offer_id: OfferId, patch: OfferPatch) -> Offer | None:
        offer = self.get(offer_id)
        if offer is None:
            return None

        def pick[T](value: T | None, current: T | None, clear: bool) -> T | None:
            if clear:
                return None
            return current if value is None else value

        updated = replace(
            offer,
            currency=offer.currency if patch.currency is None else patch.currency,
            salary_min=pick(patch.salary_min, offer.salary_min, patch.clear_salary_min),
            salary_max=pick(patch.salary_max, offer.salary_max, patch.clear_salary_max),
            equity_notes=pick(patch.equity_notes, offer.equity_notes, patch.clear_equity_notes),
            benefits_notes=pick(
                patch.benefits_notes, offer.benefits_notes, patch.clear_benefits_notes
            ),
            status=offer.status if patch.status is None else patch.status,
            decided_at=pick(patch.decided_at, offer.decided_at, patch.clear_decided_at),
            notes=pick(patch.notes, offer.notes, patch.clear_notes),
            updated_at=NOW,
        )
        self.offers = [updated if o.id == offer_id else o for o in self.offers]
        return updated

    def delete(self, offer_id: OfferId) -> bool:
        before = len(self.offers)
        self.offers = [o for o in self.offers if o.id != offer_id]
        return len(self.offers) < before
