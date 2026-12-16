"""Unit tests for portfolio content domain types (domain.portfolio_content)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.portfolio_content import (
    LINK_LABEL_MAX_LENGTH,
    LINK_URL_MAX_LENGTH,
    MAX_ITEMS_PER_GROUP,
    MAX_LINKS,
    NAME_MAX_LENGTH,
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
    SkillGroup,
)
from job_tracker_api.domain.validation import TEXT_MAX_LENGTH, DomainValidationError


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
        ok = PortfolioBasics(
            full_name="Ada",
            links=tuple(
                PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url=f"https://x{i}.dev")
                for i in range(MAX_LINKS)
            ),
        )
        assert len(ok.links) == MAX_LINKS

    def test_full_name_length_boundary(self) -> None:
        assert PortfolioBasics(full_name="n" * NAME_MAX_LENGTH).full_name
        with pytest.raises(DomainValidationError):
            PortfolioBasics(full_name="n" * (NAME_MAX_LENGTH + 1))

    def test_optional_fields_bounded_at_text_max(self) -> None:
        for field in ("headline", "subtitle", "location", "pronouns"):
            ok = PortfolioBasics(full_name="Ada")
            object.__setattr__(ok, field, "x" * TEXT_MAX_LENGTH)
            PortfolioBasics.__post_init__(ok)
            assert getattr(ok, field) == "x" * TEXT_MAX_LENGTH
            bad = PortfolioBasics(full_name="Ada")
            object.__setattr__(bad, field, "x" * (TEXT_MAX_LENGTH + 1))
            with pytest.raises(DomainValidationError):
                PortfolioBasics.__post_init__(bad)

    def test_from_dict_optional_coercion_and_defaults(self) -> None:
        basics = PortfolioBasics.from_dict({"full_name": "Ada", "headline": 7, "links": "junk"})
        assert basics.headline == "7"
        assert basics.links == ()
        with pytest.raises(KeyError):
            PortfolioBasics.from_dict({})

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

    def test_url_and_label_bounds(self) -> None:
        ok = PortfolioLink(
            kind=PortfolioLinkKind.WEBSITE,
            url="u" * LINK_URL_MAX_LENGTH,
            label="l" * LINK_LABEL_MAX_LENGTH,
        )
        assert ok.url == "u" * LINK_URL_MAX_LENGTH
        with pytest.raises(DomainValidationError):
            PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="u" * (LINK_URL_MAX_LENGTH + 1))
        with pytest.raises(DomainValidationError):
            PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="https://x.dev", label="l" * 101)
        with pytest.raises(DomainValidationError):
            PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="  ")

    def test_kind_coerced_from_string_at_runtime(self) -> None:
        link = PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="https://x.dev")
        object.__setattr__(link, "kind", "email")
        PortfolioLink.__post_init__(link)
        assert link.kind is PortfolioLinkKind.EMAIL
        object.__setattr__(link, "kind", "bogus")
        with pytest.raises(ValueError, match="bogus"):
            PortfolioLink.__post_init__(link)


class TestSkillGroup:
    def test_items_bounded_and_cleaned(self) -> None:
        group = SkillGroup(category="Backend", items=("Python", "  Go  "))
        assert group.category == "backend"
        assert group.items == ("Python", "Go")
        with pytest.raises(DomainValidationError):
            SkillGroup(category="c", items=("",))
        with pytest.raises(DomainValidationError):
            SkillGroup(category="c", items=("i" * 101,))
        with pytest.raises(DomainValidationError):
            SkillGroup(category="c", items=tuple(f"i{i}" for i in range(MAX_ITEMS_PER_GROUP + 1)))
        ok = SkillGroup(category="c", items=tuple(f"i{i}" for i in range(MAX_ITEMS_PER_GROUP)))
        assert len(ok.items) == MAX_ITEMS_PER_GROUP
