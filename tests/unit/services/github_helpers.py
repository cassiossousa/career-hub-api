"""Shared GithubRepo builder for github service tests."""

from __future__ import annotations

from typing import TypedDict, Unpack

from job_tracker_api.domain.github_projects import GithubRepo


class RepoOverrides(TypedDict, total=False):
    html_url: str
    description: str | None
    homepage: str | None
    stargazers_count: int
    language: str | None
    topics: tuple[str, ...]


def repo(name: str = "demo-app", **overrides: Unpack[RepoOverrides]) -> GithubRepo:
    return GithubRepo(
        name=name,
        html_url=overrides.get("html_url", "https://github.com/octo/demo-app"),
        description=overrides.get("description", "A demo"),
        homepage=overrides.get("homepage", ""),
        stargazers_count=overrides.get("stargazers_count", 10),
        language=overrides.get("language", "TypeScript"),
        topics=overrides.get("topics", ("featured", "resume", "react")),
    )
