"""Unit tests for the flat slot->value map (domain.apply_slot_values)."""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.apply_slot_values import slot_values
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

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _fact(key: str, value: str) -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.CONTACT,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        links=(PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),),
    )


class TestSlotValues:
    def test_fact_wins_over_basics(self) -> None:
        values = slot_values(facts=[_fact("email", "fact@x.com")], basics=_basics())
        assert values["email"] == "fact@x.com"

    def test_basics_fill_when_no_fact(self) -> None:
        values = slot_values(facts=[], basics=_basics())
        assert values["email"] == "ada@example.com"
        assert values["full_name"] == "Ada Lovelace"

    def test_no_basics_and_no_facts_leaves_slots_absent(self) -> None:
        values = slot_values(facts=[], basics=None)
        assert values == {}

    def test_salary_expectation_only_when_unclaimed(self) -> None:
        values = slot_values(facts=[], basics=None, salary_expectation="R$ 10.000")
        assert values["salary_expectation"] == "R$ 10.000"

    def test_fact_claimed_salary_blocks_expectation(self) -> None:
        values = slot_values(
            facts=[_fact("salary_expectation", "R$ 20.000")],
            basics=None,
            salary_expectation="R$ 10.000",
        )
        assert values["salary_expectation"] == "R$ 20.000"

    def test_suffix_collision_does_not_shadow_exact_slot(self) -> None:
        # "relocation" ends with "location" but is a different canonical
        # answer — it must not claim the location slot (live fill bug).
        values = slot_values(
            facts=[
                _fact("location", "Salvador, BA"),
                _fact("relocation", "Yes"),
            ],
            basics=None,
        )
        assert values["location"] == "Salvador, BA"
        assert values["relocation"] == "Yes"
