"""Unit tests for resume-basics slot answers (domain.apply_answer_basics)."""

from __future__ import annotations

from job_tracker_api.domain.apply_answer_basics import _split_name, builtin_answer
from job_tracker_api.domain.apply_forms import ApplyAnswerSource
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        location="London",
        pronouns="she/her",
        links=(
            PortfolioLink(kind=PortfolioLinkKind.LINKEDIN, url="https://linkedin.com/in/ada"),
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
        ),
    )


def _value(slot: str, basics: PortfolioBasics) -> str:
    answer = builtin_answer(slot, basics=basics)
    assert answer is not None
    return answer.value


class TestSplitName:
    def test_two_parts(self) -> None:
        assert _split_name("Ada Lovelace") == ("Ada", "Lovelace")

    def test_single_part_has_no_last(self) -> None:
        assert _split_name("Ada") == ("Ada", None)

    def test_empty_gives_nones(self) -> None:
        assert _split_name("") == (None, None)

    def test_many_parts_join_last(self) -> None:
        assert _split_name("Mary Jane Watson") == ("Mary", "Jane Watson")


class TestBuiltinAnswer:
    def test_full_name_uses_resume_source(self) -> None:
        answer = builtin_answer("full_name", basics=_basics())
        assert answer is not None
        assert answer.value == "Ada Lovelace"
        assert answer.source is ApplyAnswerSource.RESUME
        assert answer.confidence == 0.9

    def test_first_and_last_name(self) -> None:
        basics = _basics()
        first = builtin_answer("first_name", basics=basics)
        last = builtin_answer("last_name", basics=basics)
        assert first is not None
        assert first.value == "Ada"
        assert last is not None
        assert last.value == "Lovelace"
        assert first.confidence == 0.9
        assert last.confidence == 0.9

    def test_attribute_slots(self) -> None:
        basics = _basics()
        assert _value("location", basics) == "London"
        assert _value("pronouns", basics) == "she/her"

    def test_email_strips_mailto(self) -> None:
        assert _value("email", _basics()) == "ada@example.com"

    def test_linkedin_url(self) -> None:
        assert _value("linkedin", _basics()) == "https://linkedin.com/in/ada"

    def test_mailto_prefix_only_stripped_for_email(self) -> None:
        basics = PortfolioBasics(
            full_name="Ada",
            links=(PortfolioLink(kind=PortfolioLinkKind.WEBSITE, url="mailto:keep@example.com"),),
        )
        assert _value("website", basics) == "mailto:keep@example.com"

    def test_missing_link_returns_none(self) -> None:
        basics = PortfolioBasics(full_name="Ada", links=())
        assert builtin_answer("github", basics=basics) is None

    def test_unknown_slot_returns_none(self) -> None:
        assert builtin_answer("favorite_color", basics=_basics()) is None
