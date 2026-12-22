"""Unit tests for canonical-slot fact matching (domain.apply_facts)."""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.apply_facts import _find_fact, _key_matches_slot, _norm
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _fact(key: str, value: str = "v") -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.CONTACT,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


class TestNorm:
    def test_transliterates_and_strips_separators(self) -> None:
        assert _norm("Ação & Co.") == "acaoco"

    def test_lowercases(self) -> None:
        assert _norm("LINKEDIN_URL") == "linkedinurl"


class TestKeyMatchesSlot:
    def test_exact_and_affix(self) -> None:
        assert _key_matches_slot("email", "email")
        assert _key_matches_slot("work_email", "email")
        assert _key_matches_slot("email_backup", "email")
        assert _key_matches_slot("emailaddress", "email")

    def test_unrelated_key_rejected(self) -> None:
        assert not _key_matches_slot("phone", "email")

    def test_mid_string_containment_matches(self) -> None:
        assert _key_matches_slot("theemailbackup", "email")
        assert not _key_matches_slot("e-mailx", "email")

    def test_four_char_key_matches(self) -> None:
        assert _key_matches_slot("mail", "mail")


class TestFindFact:
    def test_exact_key_wins(self) -> None:
        facts = [_fact("email", "a@x.com"), _fact("phone", "123")]
        assert _find_fact(facts, "email") is facts[0]

    def test_affix_match(self) -> None:
        facts = [_fact("work_email", "w@x.com")]
        assert _find_fact(facts, "email") is facts[0]

    def test_short_keys_are_ignored(self) -> None:
        # Keys under 4 normalized chars never match — too collision-prone.
        facts = [_fact("qa", "yes")]
        assert _find_fact(facts, "qa") is None

    def test_longest_key_wins(self) -> None:
        facts = [_fact("email", "short@x.com"), _fact("work_email_address", "long@x.com")]
        assert _find_fact(facts, "email") is facts[1]

    def test_no_match_returns_none(self) -> None:
        assert _find_fact([_fact("phone")], "email") is None
        assert _find_fact([], "email") is None

    def test_equal_length_tie_keeps_first(self) -> None:
        facts = [_fact("work_mail", "first"), _fact("home_mail", "second")]
        assert _find_fact(facts, "mail") is facts[0]

    def test_four_char_fact_key_matches(self) -> None:
        facts = [_fact("mail", "a@x.com")]
        assert _find_fact(facts, "mail") is facts[0]

    def test_suffix_collision_rejected_at_boundary(self) -> None:
        # "relocation" affix-matches "location" on normalized text but has no
        # "_" boundary — it must not claim the location slot.
        facts = [_fact("location", "Salvador"), _fact("relocation", "Yes")]
        assert _find_fact(facts, "location") is facts[0]
        assert _find_fact(facts, "relocation") is facts[1]
