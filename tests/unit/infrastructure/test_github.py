"""Unit tests for the GitHub REST client (httpx MockTransport, no network)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from job_tracker_api.domain.github_projects import GithubApiError
from job_tracker_api.infrastructure.github import GithubRestClient


def client_with(handler: Callable[[httpx.Request], httpx.Response]) -> GithubRestClient:
    return GithubRestClient(transport=httpx.MockTransport(handler))


def repo_payload(name: str = "demo", **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": name,
        "html_url": f"https://github.com/octo/{name}",
        "description": "desc",
        "homepage": "https://demo.example.com",
        "stargazers_count": 7,
        "language": "Python",
        "topics": ["featured"],
    }
    payload.update(overrides)
    return payload


class TestListRepos:
    def test_parses_repo_fields(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/users/octo/repos"
            assert request.url.params["page"] == "1"
            return httpx.Response(200, json=[repo_payload()])

        repos = client_with(handler).list_repos("octo")
        (item,) = repos
        assert item.name == "demo"
        assert item.html_url == "https://github.com/octo/demo"
        assert item.stargazers_count == 7
        assert item.topics == ("featured",)

    def test_paginates_until_short_page(self) -> None:
        pages: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            page = int(request.url.params["page"])
            pages.append(page)
            # Full page of 100 on page 1, short page on page 2.
            count = 100 if page == 1 else 3
            return httpx.Response(200, json=[repo_payload(f"r{i}") for i in range(count)])

        repos = client_with(handler).list_repos("octo")
        assert pages == [1, 2]
        assert len(repos) == 103

    def test_skips_malformed_entries(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[repo_payload(), {"unexpected": "shape"}, "nope"])

        repos = client_with(handler).list_repos("octo")
        assert len(repos) == 1

    def test_http_error_raises_github_api_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"message": "boom"})

        with pytest.raises(GithubApiError):
            client_with(handler).list_repos("octo")

    def test_non_list_payload_raises(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"message": "not a list"})

        with pytest.raises(GithubApiError):
            client_with(handler).list_repos("octo")


class TestGetReadme:
    def test_returns_raw_markdown(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/repos/octo/demo/readme"
            assert "raw" in request.headers["accept"]
            return httpx.Response(200, text="# Hello\n\nReadme body")

        assert client_with(handler).get_readme("octo", "demo") == "# Hello\n\nReadme body"

    def test_404_returns_none(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"message": "Not Found"})

        assert client_with(handler).get_readme("octo", "demo") is None

    def test_token_header_sent_when_configured(self) -> None:
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["auth"] = request.headers.get("authorization", "")
            return httpx.Response(200, json=[])

        client = GithubRestClient(token="secret-token", transport=httpx.MockTransport(handler))
        client.list_repos("octo")
        assert seen["auth"] == "Bearer secret-token"

    def test_no_auth_header_without_token(self) -> None:
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["auth"] = request.headers.get("authorization", "")
            return httpx.Response(200, json=[])

        client = client_with(handler)
        client.list_repos("octo")
        assert seen["auth"] == ""

    def test_user_agent_identifies_repo(self) -> None:
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["ua"] = request.headers.get("user-agent", "")
            return httpx.Response(200, json=[])

        client_with(handler).list_repos("octo")
        assert seen["ua"] == "career-hub-api"
