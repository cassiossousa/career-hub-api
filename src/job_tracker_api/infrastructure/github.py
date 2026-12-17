"""GitHub REST client for the public projects feed.

Thin httpx wrapper: token auth when configured, bounded timeouts, repo
pagination, and raw README fetch. All failures raise ``GithubApiError``;
callers translate to domain errors. See
``.agents/context/0041-public-github-projects.md``.
"""

from __future__ import annotations

from collections.abc import Mapping

import httpx

from job_tracker_api.domain.github_projects import GithubApiError, GithubRepo

API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 15.0
REPOS_PER_PAGE = 100
MAX_REPO_PAGES = 5
README_ACCEPT = "application/vnd.github.raw+json"


def _is_str_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _opt_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _opt_int(value: object) -> int:
    return value if isinstance(value, int) else 0


def _parse_repo(payload: object) -> GithubRepo | None:
    """Narrow one repo JSON object; malformed entries are skipped."""
    if not isinstance(payload, dict):
        return None
    name = payload.get("name")
    html_url = payload.get("html_url")
    if not isinstance(name, str) or not isinstance(html_url, str):
        return None
    topics = payload.get("topics", [])
    return GithubRepo(
        name=name,
        html_url=html_url,
        description=_opt_str(payload.get("description")),
        homepage=_opt_str(payload.get("homepage")),
        stargazers_count=_opt_int(payload.get("stargazers_count", 0)),
        language=_opt_str(payload.get("language")),
        topics=tuple(topics) if _is_str_list(topics) else (),
    )


class GithubRestClient:
    """Synchronous GitHub REST client implementing ``GithubProjectsSource``."""

    def __init__(
        self,
        *,
        token: str = "",
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "career-hub-api",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            base_url=API_BASE,
            timeout=timeout,
            follow_redirects=True,
            headers=headers,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _get(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, int] | None = None,
    ) -> httpx.Response:
        try:
            response = self._client.get(
                path,
                headers=dict(headers) if headers else None,
                params=dict(params) if params else None,
            )
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET {path} failed: {exc}") from exc
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET {path} failed: {exc}") from exc
        return response

    def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
        repos: list[GithubRepo] = []
        for page in range(1, MAX_REPO_PAGES + 1):
            response = self._get(
                f"/users/{username}/repos",
                params={"page": page, "per_page": REPOS_PER_PAGE},
            )
            try:
                payload = response.json()
            except ValueError as exc:
                raise GithubApiError(f"GET /users/{username}/repos failed: bad JSON") from exc
            if not isinstance(payload, list):
                raise GithubApiError(f"GET /users/{username}/repos failed: expected a list")
            repos.extend(repo for item in payload if (repo := _parse_repo(item)) is not None)
            # GitHub paginates by count, not content — stop on a short page.
            if len(payload) < REPOS_PER_PAGE:
                break
        return tuple(repos)

    def get_readme(self, owner: str, repo: str) -> str | None:
        try:
            response = self._client.get(
                f"/repos/{owner}/{repo}/readme",
                headers={"Accept": README_ACCEPT},
            )
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET /repos/{owner}/{repo}/readme failed: {exc}") from exc
        if response.status_code == 404:
            return None
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET /repos/{owner}/{repo}/readme failed: {exc}") from exc
        return response.text

    def get_readme_variant(self, owner: str, repo: str, filename: str) -> str | None:
        """Fetch an arbitrary repo file (e.g. ``README.pt-BR.md``) as raw text."""
        path = f"/repos/{owner}/{repo}/contents/{filename}"
        try:
            response = self._client.get(
                path,
                headers={"Accept": README_ACCEPT},
            )
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET {path} failed: {exc}") from exc
        if response.status_code == 404:
            return None
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise GithubApiError(f"GET {path} failed: {exc}") from exc
        return response.text
