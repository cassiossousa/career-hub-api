"""PortfolioService tests with in-memory fake repositories."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio import (
    PortfolioBasics,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.validation import PortfolioNotFoundError
from job_tracker_api.services.portfolio import PortfolioService
from tests.support.fakes import (
    FakePortfolioRepository,
    portfolio_content,
)


class TestPortfolioService:
    def test_get_404_until_upsert(self) -> None:
        service = PortfolioService(FakePortfolioRepository(None))
        with pytest.raises(PortfolioNotFoundError):
            service.get_portfolio()

    def test_upsert_roundtrip(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        content = portfolio_content()
        portfolio_doc = service.upsert_portfolio("en", content, PortfolioFilters(remote_only=True))
        assert portfolio_doc.documents["en"].basics.full_name == "Cassio"
        assert portfolio_doc.filters.remote_only is True
        assert service.get_portfolio().id == portfolio_doc.id
        assert len(repo.upserts) == 1
        service.upsert_portfolio("pt-BR", content, None)
        assert len(repo.upserts) == 2
        # filters=None preserves the previously stored rules
        assert service.get_portfolio().filters.remote_only is True
        assert set(service.get_portfolio().documents) == {"en", "pt-BR"}

    def test_upsert_replaces_same_locale(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        service.upsert_portfolio("en", portfolio_content(), None)
        other = PortfolioContent(
            basics=PortfolioBasics(
                full_name="Cassio R.",
                headline="Dev",
                subtitle="Sub",
                username="cassi",
                location="BR",
            )
        )
        service.upsert_portfolio("en", other, None)
        documents = service.get_portfolio().documents
        assert set(documents) == {"en"}
        assert documents["en"].basics.full_name == "Cassio R."
