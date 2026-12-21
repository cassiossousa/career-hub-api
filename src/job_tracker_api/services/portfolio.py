"""Portfolio service: singleton get/upsert of per-locale documents."""

from __future__ import annotations

from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioFilters,
    PortfolioRepository,
    assert_no_banned_typography,
)
from job_tracker_api.domain.validation import PortfolioNotFoundError, clean_locale


class PortfolioService:
    """Portfolio service: 404 until first PUT, then per-locale upsert."""

    def __init__(self, portfolio: PortfolioRepository) -> None:
        self._portfolio = portfolio

    def get_portfolio(self) -> Portfolio:
        portfolio = self._portfolio.get()
        if portfolio is None:
            raise PortfolioNotFoundError("portfolio not found")
        return portfolio

    def upsert_portfolio(
        self,
        locale: str,
        content: PortfolioContent,
        filters: PortfolioFilters | None,
    ) -> Portfolio:
        assert_no_banned_typography(content)
        return self._portfolio.upsert(clean_locale(locale), content, filters)
