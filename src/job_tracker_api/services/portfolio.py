"""Portfolio service: singleton get/upsert."""

from __future__ import annotations

from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioRepository,
)
from job_tracker_api.domain.validation import PortfolioNotFoundError


class PortfolioService:
    """Portfolio service: 404 until first PUT, then upsert."""

    def __init__(self, portfolio: PortfolioRepository) -> None:
        self._portfolio = portfolio

    def get_portfolio(self) -> Portfolio:
        portfolio = self._portfolio.get()
        if portfolio is None:
            raise PortfolioNotFoundError("portfolio not found")
        return portfolio

    def upsert_portfolio(self, content: PortfolioContent) -> Portfolio:
        return self._portfolio.upsert(content)
