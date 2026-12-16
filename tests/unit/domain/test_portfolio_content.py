"""Unit tests for portfolio content domain types (domain.portfolio_content)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio_content import (
    MAX_LINKS,
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)
from job_tracker_api.domain.validation import DomainValidationError


class TestPortfolioBasics:
    def test_strips_and_requires_full_name(self) -> None:
        basics = PortfolioBasics(full_name="  Ada Lovelace  ")
        assert basics.full_name == "Ada Lovelace"
        with pytest.raises(DomainValidationError):
            PortfolioBasics(full_name="   ")

    def test_blank_optionals_become_none(self) -> None:
        basics = PortfolioBasics(full_name="Ada", headline="  ", location=None)
        assert basics.headline is None
        assert basics.location is None

    def test_links_capped(self) -> None:
        links = tuple(
            PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url=f"https://x{i}.dev")
            for i in range(MAX_LINKS + 1)
        )
        with pytest.raises(DomainValidationError, match="links"):
            PortfolioBasics(full_name="Ada", links=links)

    def test_dict_roundtrip(self) -> None:
        basics = PortfolioBasics(
            full_name="Ada",
            headline="Engineer",
            links=(PortfolioLink(kind=PortfolioLinkKind.GITHUB, url="https://github.com/ada"),),
        )
        assert PortfolioBasics.from_dict(basics.to_dict()) == basics


class TestPortfolioLink:
    def test_from_dict_roundtrip(self) -> None:
        link = PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:a@x.com", label="Email")
        assert PortfolioLink.from_dict(link.to_dict()) == link

    def test_from_dict_defaults_label_none(self) -> None:
        link = PortfolioLink.from_dict({"kind": "github", "url": "https://github.com/ada"})
        assert link.kind is PortfolioLinkKind.GITHUB
        assert link.label is None
