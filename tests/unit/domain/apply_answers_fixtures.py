"""Shared builders for apply-answer domain tests."""

from __future__ import annotations

from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from tests.support.fakes.builders import NOW


def _fact(key: str, value: str = "fact-value") -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.WORK_AUTHORIZATION,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        location="London",
        links=(
            PortfolioLink(kind=PortfolioLinkKind.LINKEDIN, url="https://linkedin.com/in/ada"),
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
        ),
    )
