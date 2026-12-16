"""In-memory PortfolioRepository for the singleton portfolio."""

from __future__ import annotations

from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.validation import PortfolioId
from tests.support.fakes.builders import NOW


class FakePortfolioRepository:
    def __init__(self, portfolio: Portfolio | None = None) -> None:
        self._portfolio = portfolio
        self.upserts: list[tuple[str, PortfolioContent, PortfolioFilters | None]] = []

    def get(self) -> Portfolio | None:
        return self._portfolio

    def upsert(
        self,
        locale: str,
        content: PortfolioContent,
        filters: PortfolioFilters | None,
    ) -> Portfolio:
        self.upserts.append((locale, content, filters))
        documents = dict(self._portfolio.documents) if self._portfolio else {}
        documents[locale] = content
        self._portfolio = Portfolio(
            id=PortfolioId(1),
            filters=(
                filters
                if filters is not None
                else (self._portfolio.filters if self._portfolio else PortfolioFilters())
            ),
            documents=documents,
            created_at=NOW,
            updated_at=NOW,
        )
        return self._portfolio
