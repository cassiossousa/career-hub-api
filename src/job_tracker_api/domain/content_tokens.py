"""`{{dev_years}}` content token: years of dev experience, resolved on output.

Stored portfolio/resume documents may embed ``{{dev_years}}`` anywhere in
free text; readers resolve it against ``DEV_SINCE`` so the claim never goes
stale. Resolution is deliberately *not* done at repository read time — the
token must survive resume seeding, editor round-trips, and the committed
portfolio snapshot. Only output edges call this module: apply artifacts,
LLM prompt inputs, and the frontend renderers (see
``packages/ui/pdf/contentTokens.ts`` in career-hub, which mirrors
``DEV_SINCE``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from typing import overload

from job_tracker_api.domain.portfolio import PortfolioContent
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.resumes import ResumeContent

DEV_SINCE = date(2015, 12, 15)
DEV_YEARS_PLACEHOLDER = "{{dev_years}}"


def years_of_experience(on: date) -> int:
    """Full years elapsed since ``DEV_SINCE``, clamped at zero."""
    years = on.year - DEV_SINCE.year
    if (on.month, on.day) < (DEV_SINCE.month, DEV_SINCE.day):
        years -= 1
    return max(0, years)


def resolve_tokens_text(text: str, *, today: date) -> str:
    """Replace every ``{{dev_years}}`` occurrence in ``text``."""
    return text.replace(DEV_YEARS_PLACEHOLDER, str(years_of_experience(today)))


def _resolve_node(value: object, years: int) -> object:
    if isinstance(value, str):
        return value.replace(DEV_YEARS_PLACEHOLDER, str(years))
    if isinstance(value, list):
        return [_resolve_node(item, years) for item in value]
    if isinstance(value, Mapping):
        return _resolve_mapping(value, years)
    return value


def _resolve_mapping(value: Mapping[str, object], years: int) -> dict[str, object]:
    return {key: _resolve_node(item, years) for key, item in value.items()}


@overload
def resolve_content_tokens(content: ResumeContent, *, today: date) -> ResumeContent: ...


@overload
def resolve_content_tokens(content: PortfolioContent, *, today: date) -> PortfolioContent: ...


@overload
def resolve_content_tokens(content: PortfolioBasics, *, today: date) -> PortfolioBasics: ...


def resolve_content_tokens(
    content: ResumeContent | PortfolioContent | PortfolioBasics, *, today: date
) -> ResumeContent | PortfolioContent | PortfolioBasics:
    """Return ``content`` with ``{{dev_years}}`` resolved in every string.

    Round-trips through ``to_dict``/``from_dict`` so every current and
    future text field is covered; re-validation is safe because resolved
    text is never longer than the token. ``skill_groups`` is derived
    output that ``from_dict`` discards, so it is carried over explicitly.
    """
    resolved = _resolve_mapping(content.to_dict(), years_of_experience(today))
    if isinstance(content, ResumeContent):
        rebuilt = ResumeContent.from_dict(resolved)
        return replace(rebuilt, skill_groups=content.skill_groups)
    if isinstance(content, PortfolioContent):
        rebuilt_content = PortfolioContent.from_dict(resolved)
        return replace(rebuilt_content, skill_groups=content.skill_groups)
    return PortfolioBasics.from_dict(resolved)
