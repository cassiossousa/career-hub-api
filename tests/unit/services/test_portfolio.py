"""PortfolioService tests with in-memory fake repositories."""

from __future__ import annotations

from dataclasses import replace

import pytest

from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioBasics,
    PortfolioContent,
    PortfolioFilters,
)
from job_tracker_api.domain.validation import DomainValidationError, PortfolioNotFoundError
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
        assert portfolio_doc.documents["en"].basics.full_name == "Ada"
        assert portfolio_doc.filters.remote_only is True
        assert service.get_portfolio().id == portfolio_doc.id
        assert len(repo.upserts) == 1
        service.upsert_portfolio("pt-BR", content, None)
        assert len(repo.upserts) == 2
        # filters=None preserves the previously stored rules
        assert service.get_portfolio().filters.remote_only is True
        assert set(service.get_portfolio().documents) == {"en", "pt-BR"}

    def test_upsert_rejects_banned_typography_in_summary(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        bad = replace(portfolio_content(), summary="Senior — engineer")
        with pytest.raises(DomainValidationError, match="summary"):
            service.upsert_portfolio("en", bad, None)
        assert repo.upserts == []

    def test_upsert_rejects_banned_typography_in_nested_bullet(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        bullet = ExperienceBullet(text="shipped — fast")
        entry = ExperienceEntry(
            company="Acme",
            role="Dev",
            location=None,
            start="2021-03",
            end=None,
            present=False,
            bullets=(bullet,),
        )
        bad = replace(portfolio_content(), experience=(entry,))
        with pytest.raises(DomainValidationError, match="experience"):
            service.upsert_portfolio("en", bad, None)
        assert repo.upserts == []

    def test_upsert_replaces_same_locale(self) -> None:
        repo = FakePortfolioRepository(None)
        service = PortfolioService(repo)
        service.upsert_portfolio("en", portfolio_content(), None)
        other = PortfolioContent(
            basics=PortfolioBasics(
                full_name="Ada L.",
                headline="Dev",
                subtitle="Sub",
                location="BR",
            )
        )
        service.upsert_portfolio("en", other, None)
        documents = service.get_portfolio().documents
        assert set(documents) == {"en"}
        assert documents["en"].basics.full_name == "Ada L."
