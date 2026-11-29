"""Portfolio entity, document parsing, and language tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain import portfolio as port_domain
from job_tracker_api.domain import validation as val

from .portfolio_fixtures import _base_basics


class TestPortfolioEntity:
    def test_portfolio_entity_validates_documents(self) -> None:
        content = port_domain.PortfolioContent(basics=_base_basics())
        portfolio = port_domain.Portfolio(
            id=val.PortfolioId(1),
            filters=port_domain.PortfolioFilters(),
            documents={"en": content, "pt-BR": content},
            created_at=datetime(2025, 1, 1, tzinfo=UTC),
            updated_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert set(portfolio.documents) == {"en", "pt-BR"}
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        with pytest.raises(val.DomainValidationError):
            port_domain.Portfolio(
                id=val.PortfolioId(1),
                filters=port_domain.PortfolioFilters(),
                documents={"EN": content},
                created_at=datetime(2025, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC),
            )
        docs = port_domain.documents_from({"en": content.to_dict(), "pt-BR": content.to_dict()})
        assert set(docs) == {"en", "pt-BR"}
        assert docs["en"].basics.full_name == "Cassio Sousa"

    def test_content_from_dict_skips_non_mapping_items(self) -> None:
        data = _base_basics().to_dict()
        doc = {
            "basics": data,
            "experience": [
                "junk",
                {
                    "company": "A",
                    "role": "r",
                    "location": None,
                    "start": "2020-01",
                    "end": None,
                    "bullets": [],
                },
            ],
            "skill_groups": "not-a-list",
            "projects": [42],
        }
        content = port_domain.PortfolioContent.from_dict(doc)
        assert len(content.experience) == 1
        assert content.skill_groups == ()
        assert content.projects == ()

    def test_languages_roundtrip_and_bound(self) -> None:
        language = port_domain.PortfolioLanguage(
            language=port_domain.LanguageName.ENGLISH,
            proficiency="c1",
            labels={"pt-BR": port_domain.LanguageLabels(name="Inglês", proficiency="Avançado")},
        )
        content = port_domain.PortfolioContent(basics=_base_basics(), languages=(language,))
        restored = port_domain.PortfolioContent.from_dict(content.to_dict())
        assert restored.languages == (language,)
        assert restored.languages[0].display_name("pt-BR") == "Inglês"
        with pytest.raises(val.DomainValidationError):
            port_domain.PortfolioContent(
                basics=_base_basics(),
                languages=tuple(
                    port_domain.PortfolioLanguage(
                        language=port_domain.LanguageName.ENGLISH,
                        proficiency="a1",
                    )
                    for _ in range(port_domain.MAX_PORTFOLIO_LANGUAGES + 1)
                ),
            )
