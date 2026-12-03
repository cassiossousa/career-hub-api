"""Offer persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from job_tracker_api.domain.offers import (
    Offer,
    OfferDraft,
    OfferPatch,
    OfferStatus,
)
from job_tracker_api.domain.validation import ApplicationId, OfferId
from job_tracker_api.infrastructure.models import OfferModel
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyOfferRepository:
    """Offer CRUD against the offers table."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def list_by_application(
        self, application_id: ApplicationId, *, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        where = OfferModel.application_id == int(application_id)
        total = self._session.scalar(select(func.count()).select_from(OfferModel).where(where))
        stmt = (
            select(OfferModel)
            .where(where)
            .order_by(OfferModel.created_at.desc(), OfferModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = self._session.scalars(stmt).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def list_all(
        self, *, status: OfferStatus | None, limit: int, offset: int
    ) -> tuple[list[Offer], int]:
        stmt = select(OfferModel)
        count_stmt = select(func.count()).select_from(OfferModel)
        if status is not None:
            stmt = stmt.where(OfferModel.status == status.value)
            count_stmt = count_stmt.where(OfferModel.status == status.value)
        total = self._session.scalar(count_stmt)
        rows = self._session.scalars(
            stmt.order_by(OfferModel.created_at.desc(), OfferModel.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._to_domain(row) for row in rows], int(total or 0)

    @retry_read
    def get(self, offer_id: OfferId) -> Offer | None:
        row = self._session.get(OfferModel, int(offer_id))
        return self._to_domain(row) if row is not None else None

    @retry_read
    def has_accepted(
        self, application_id: ApplicationId, *, exclude: OfferId | None = None
    ) -> bool:
        stmt = select(OfferModel.id).where(
            OfferModel.application_id == int(application_id),
            OfferModel.status == OfferStatus.ACCEPTED.value,
        )
        if exclude is not None:
            stmt = stmt.where(OfferModel.id != int(exclude))
        return self._session.scalar(stmt.limit(1)) is not None

    def add(self, draft: OfferDraft) -> Offer:
        model = OfferModel(
            application_id=int(draft.application_id),
            currency=draft.currency,
            salary_min=draft.salary_min,
            salary_max=draft.salary_max,
            equity_notes=draft.equity_notes,
            benefits_notes=draft.benefits_notes,
            status=draft.status.value,
            decided_at=draft.decided_at,
            notes=draft.notes,
        )
        self._session.add(model)
        self._session.flush()
        return self._to_domain(model)

    def update(self, offer_id: OfferId, patch: OfferPatch) -> Offer | None:
        model = self._session.get(OfferModel, int(offer_id))
        if model is None:
            return None
        if patch.currency is not None:
            model.currency = patch.currency
        self._apply_nullable_fields(model, patch)
        if patch.status is not None:
            model.status = patch.status.value
        model.updated_at = datetime.now(UTC)
        self._session.flush()
        return self._to_domain(model)

    @staticmethod
    def _apply_nullable_fields(model: OfferModel, patch: OfferPatch) -> None:
        for attr, clear, value in (
            ("salary_min", patch.clear_salary_min, patch.salary_min),
            ("salary_max", patch.clear_salary_max, patch.salary_max),
            ("equity_notes", patch.clear_equity_notes, patch.equity_notes),
            ("benefits_notes", patch.clear_benefits_notes, patch.benefits_notes),
            ("decided_at", patch.clear_decided_at, patch.decided_at),
            ("notes", patch.clear_notes, patch.notes),
        ):
            if clear:
                setattr(model, attr, None)
            elif value is not None:
                setattr(model, attr, value)

    def delete(self, offer_id: OfferId) -> bool:
        model = self._session.get(OfferModel, int(offer_id))
        if model is None:
            return False
        self._session.delete(model)
        self._session.flush()
        return True

    @staticmethod
    def _to_domain(model: OfferModel) -> Offer:
        return Offer(
            id=OfferId(model.id),
            application_id=ApplicationId(model.application_id),
            currency=model.currency,
            salary_min=model.salary_min,
            salary_max=model.salary_max,
            equity_notes=model.equity_notes,
            benefits_notes=model.benefits_notes,
            status=OfferStatus(model.status),
            decided_at=model.decided_at,
            notes=model.notes,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
