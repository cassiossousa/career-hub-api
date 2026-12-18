"""``{{dev_years}}`` token resolution for stored portfolio/resume content."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from job_tracker_api.domain.content_tokens import (
    DEV_SINCE,
    DEV_YEARS_PLACEHOLDER,
    resolve_content_tokens,
    resolve_tokens_text,
    years_of_experience,
)
from job_tracker_api.domain.portfolio import (
    ExperienceBullet,
    ExperienceEntry,
    PortfolioContent,
    SkillGroup,
)
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from tests.support.fakes.builders import portfolio_content, resume_content

TODAY = date(2026, 12, 18)


def test_years_of_experience_counts_full_years() -> None:
    assert years_of_experience(TODAY) == 11


def test_years_of_experience_waits_for_the_anniversary() -> None:
    assert years_of_experience(date(2026, 12, 14)) == 10
    assert years_of_experience(date(2026, 12, 15)) == 11
    assert years_of_experience(date(2016, 12, 15)) == 1


def test_years_of_experience_is_zero_on_and_before_dev_since() -> None:
    assert date(2015, 12, 15) == DEV_SINCE
    assert years_of_experience(DEV_SINCE) == 0
    assert years_of_experience(date(2015, 12, 14)) == 0


def test_resolve_tokens_text_replaces_every_occurrence() -> None:
    text = f"{DEV_YEARS_PLACEHOLDER}+ years across {DEV_YEARS_PLACEHOLDER} roles"
    assert resolve_tokens_text(text, today=TODAY) == "11+ years across 11 roles"


def test_resolve_tokens_text_leaves_plain_text_untouched() -> None:
    assert resolve_tokens_text("no tokens", today=TODAY) == "no tokens"


def test_resume_content_resolves_token_in_every_text_field() -> None:
    content = replace(
        resume_content(),
        summary=f"Engineer with {DEV_YEARS_PLACEHOLDER}+ years",
        basics=replace(
            resume_content().basics,
            headline=f"{DEV_YEARS_PLACEHOLDER} years strong",
        ),
    )

    resolved = resolve_content_tokens(content, today=TODAY)

    assert resolved.summary == "Engineer with 11+ years"
    assert resolved.basics.headline == "11 years strong"


def test_portfolio_content_resolves_nested_entry_text() -> None:
    content = PortfolioContent(
        basics=portfolio_content().basics,
        experience=(
            ExperienceEntry(
                company="Acme",
                role="Engineer",
                location=None,
                start="2015-12",
                end=None,
                bullets=(ExperienceBullet(text=f"{DEV_YEARS_PLACEHOLDER} yrs"),),
            ),
        ),
    )

    resolved = resolve_content_tokens(content, today=TODAY)

    assert resolved.experience[0].bullets[0].text == "11 yrs"


def test_resolution_preserves_types_and_non_string_fields() -> None:
    content = replace(
        resume_content(),
        skill_groups=(SkillGroup(category="backend", items=("Python",)),),
    )
    resolved = resolve_content_tokens(content, today=TODAY)

    assert isinstance(resolved, type(content))
    assert resolved.locale == content.locale
    assert resolved.schema_version == content.schema_version
    # ``skill_groups`` is derived output ``from_dict`` would drop.
    assert resolved.skill_groups == content.skill_groups


def test_basics_resolves_headline() -> None:
    basics = PortfolioBasics(full_name="Ada", headline=f"{DEV_YEARS_PLACEHOLDER} years")
    resolved = resolve_content_tokens(basics, today=TODAY)
    assert resolved.headline == "11 years"
