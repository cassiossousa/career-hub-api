"""GitHub projects feed response schema (public read endpoint)."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from job_tracker_api.api.schemas.common import ApiModel, OptJsonInt
from job_tracker_api.domain.portfolio_content import ITEM_MAX_LENGTH
from job_tracker_api.domain.portfolio_projects import (
    SLUG_MAX_LENGTH,
    TITLE_MAX_LENGTH,
    TOPIC_MAX_LENGTH,
)
from job_tracker_api.domain.skills import SKILL_NAME_MAX_LENGTH
from job_tracker_api.domain.validation import TEXT_MAX_LENGTH


class GithubProjectSchema(ApiModel):
    """One normalized project: repo facts merged with README frontmatter."""

    slug: str = Field(min_length=1, max_length=SLUG_MAX_LENGTH)
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)
    description: str = Field(default="", max_length=TEXT_MAX_LENGTH)
    repo_url: str = Field(min_length=1, max_length=2000)
    demo_url: str | None = Field(default=None, max_length=2000)
    stars: OptJsonInt = Field(default=None, ge=0)
    technologies: list[Annotated[str, Field(min_length=1, max_length=ITEM_MAX_LENGTH)]] = Field(
        default_factory=list
    )
    summary: list[Annotated[str, Field(min_length=1, max_length=TEXT_MAX_LENGTH)]] = Field(
        default_factory=list
    )
    highlights: list[Annotated[str, Field(min_length=1, max_length=TEXT_MAX_LENGTH)]] = Field(
        default_factory=list
    )
    topics: list[Annotated[str, Field(min_length=1, max_length=TOPIC_MAX_LENGTH)]] = Field(
        default_factory=list
    )
    category: str | None = Field(default=None, max_length=TOPIC_MAX_LENGTH)
    featured: bool = False
    skills: list[Annotated[str, Field(min_length=1, max_length=SKILL_NAME_MAX_LENGTH)]] = Field(
        default_factory=list
    )


class GithubProjectsResponse(ApiModel):
    projects: list[GithubProjectSchema]
