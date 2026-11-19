"""Singleton portfolio persistence (one JSONB document with per-locale docs)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
    documents_from,
)
from job_tracker_api.domain.validation import (
    PortfolioId,
    as_mapping,
    clean_locale,
)
from job_tracker_api.infrastructure.models import PortfolioModel
from job_tracker_api.infrastructure.repositories._common import flush_translating_errors
from job_tracker_api.infrastructure.resilience import retry_read


class SqlAlchemyPortfolioRepository:
    """Singleton portfolio persistence (one JSONB document)."""

    SINGLETON_KEY = "default"

    def __init__(self, session: Session) -> None:
        self._session = session

    @retry_read
    def get(self) -> Portfolio | None:
        row = self._session.scalars(
            select(PortfolioModel).where(PortfolioModel.singleton_key == self.SINGLETON_KEY)
        ).first()
        return self._to_domain(row) if row is not None else None

    def upsert(
        self,
        locale: str,
        content: PortfolioContent,
        filters: PortfolioFilters | None,
    ) -> Portfolio:
        locale = clean_locale(locale)
        row = self._session.scalars(
            select(PortfolioModel)
            .where(PortfolioModel.singleton_key == self.SINGLETON_KEY)
            .with_for_update()
        ).first()
        if row is None:
            row = PortfolioModel(
                singleton_key=self.SINGLETON_KEY,
                data={
                    "filters": (filters or PortfolioFilters()).to_dict(),
                    "documents": {locale: content.to_dict()},
                },
            )
            self._session.add(row)
        else:
            data = dict(row.data)
            documents = dict(as_mapping(data.get("documents")))
            documents[locale] = content.to_dict()
            data["documents"] = documents
            if filters is not None:
                data["filters"] = filters.to_dict()
            row.data = data
        flush_translating_errors(self._session, duplicate_message="portfolio already exists")
        self._session.refresh(row)
        return self._to_domain(row)

    @staticmethod
    def _to_domain(model: PortfolioModel) -> Portfolio:
        blob = as_mapping(model.data)
        return Portfolio(
            id=PortfolioId(model.id),
            filters=PortfolioFilters.from_dict(as_mapping(blob.get("filters", {}))),
            documents=documents_from(blob.get("documents", {})),
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
