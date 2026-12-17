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
        assert item.description == "desc"
        assert item.homepage == "https://demo.example.com"
        assert item.language == "Python"
        assert item.stargazers_count == 7
        assert item.topics == ("featured",)

    def test_optional_fields_default_when_missing_or_wrong_type(self) -> None:
        payload = repo_payload(
            description=123,
            homepage=["not", "a", "str"],
            language=None,
            stargazers_count="many",
            topics="python",
        )

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[payload])

        (item,) = client_with(handler).list_repos("octo")
        assert item.description is None
        assert item.homepage is None
        assert item.language is None
        assert item.stargazers_count == 0
        assert item.topics == ()

    def test_missing_stargazers_count_defaults_to_zero(self) -> None:
        payload = repo_payload()
        del payload["stargazers_count"]

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[payload])

        (item,) = client_with(handler).list_repos("octo")
        assert item.stargazers_count == 0

    def test_entry_with_missing_html_url_is_skipped(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[{"name": "no-url"}, repo_payload()])

        repos = client_with(handler).list_repos("octo")
        assert [r.name for r in repos] == ["demo"]

    def test_stops_after_max_pages_of_full_results(self) -> None:
        pages: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            page = int(request.url.params["page"])
            pages.append(page)
            assert request.url.params["per_page"] == "100"
            return httpx.Response(200, json=[repo_payload(f"p{page}-{i}") for i in range(100)])

        client_with(handler).list_repos("octo")
        assert pages == [1, 2, 3, 4, 5]

    def test_bad_json_raises_with_path_in_message(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="not json")

        with pytest.raises(GithubApiError, match="bad JSON") as excinfo:
            client_with(handler).list_repos("octo")
        assert "/users/octo/repos" in str(excinfo.value)

    def test_non_list_payload_error_names_endpoint(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"message": "nope"})

        with pytest.raises(GithubApiError, match="expected a list") as excinfo:
            client_with(handler).list_repos("octo")
        assert "/users/octo/repos" in str(excinfo.value)

    def test_transport_error_message_names_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        with pytest.raises(GithubApiError, match="/users/octo/repos"):
            client_with(handler).list_repos("octo")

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

        with pytest.raises(GithubApiError, match="GET /users/octo/repos failed"):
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

    def test_request_headers_exact(self) -> None:
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["accept"] = request.headers.get("accept", "")
            seen["api_version"] = request.headers.get("x-github-api-version", "")
            return httpx.Response(200, json=[])

        client_with(handler).list_repos("octo")
        assert seen["accept"] == "application/vnd.github+json"
        assert seen["api_version"] == "2022-11-28"

    def test_client_follows_redirects(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(str(request.url))
            if len(calls) == 1:
                return httpx.Response(302, headers={"Location": "/users/octo/repos?page=2"})
            return httpx.Response(200, json=[])

        client_with(handler).list_repos("octo")
        assert len(calls) == 2


class TestGetReadmeErrors:
    def test_transport_error_names_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        with pytest.raises(GithubApiError, match="/repos/octo/demo/readme"):
            client_with(handler).get_readme("octo", "demo")

    def test_server_error_names_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"message": "boom"})

        with pytest.raises(GithubApiError, match="/repos/octo/demo/readme"):
            client_with(handler).get_readme("octo", "demo")


class TestGetReadmeVariant:
    def test_fetches_named_file_as_raw_text(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/repos/octo/demo/contents/README.pt-BR.md"
            assert "raw" in request.headers["accept"]
            return httpx.Response(200, text="# Olá")

        assert client_with(handler).get_readme_variant("octo", "demo", "README.pt-BR.md") == "# Olá"

    def test_404_returns_none(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"message": "Not Found"})

        assert client_with(handler).get_readme_variant("octo", "demo", "README.pt-BR.md") is None

    def test_http_error_names_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"message": "boom"})

        with pytest.raises(GithubApiError, match=r"/repos/octo/demo/contents/README\.pt-BR\.md"):
            client_with(handler).get_readme_variant("octo", "demo", "README.pt-BR.md")

    def test_transport_error_names_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        with pytest.raises(GithubApiError, match=r"/repos/octo/demo/contents/README\.pt-BR\.md"):
            client_with(handler).get_readme_variant("octo", "demo", "README.pt-BR.md")


class TestHeaderCasing:
    def test_client_headers_use_github_casing(self) -> None:
        seen: list[tuple[bytes, bytes]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.extend(request.headers.raw)
            return httpx.Response(200, json=[])

        GithubRestClient(token="tok", transport=httpx.MockTransport(handler)).list_repos("octo")
        assert (b"Accept", b"application/vnd.github+json") in seen
        assert (b"X-GitHub-Api-Version", b"2022-11-28") in seen
        assert (b"User-Agent", b"career-hub-api") in seen
        assert (b"Authorization", b"Bearer tok") in seen

    def test_readme_accept_header_uses_canonical_case(self) -> None:
        seen: list[tuple[bytes, bytes]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.extend(request.headers.raw)
            return httpx.Response(200, text="x")

        client_with(handler).get_readme("octo", "demo")
        assert (b"Accept", b"application/vnd.github.raw+json") in seen
