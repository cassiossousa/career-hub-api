"""Contract tests for the public portfolio site + GitHub projects reads."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.dependencies import get_github_projects_service
from job_tracker_api.domain.github_projects import GithubApiError, GithubRepo
from job_tracker_api.services.github_projects import GithubProjectsService
from tests.contract.conftest import PORTFOLIO_PAYLOAD


class StubGithubSource:
    def __init__(self, repos: tuple[GithubRepo, ...]) -> None:
        self._repos = repos

    def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
        return self._repos

    def get_readme(self, owner: str, repo: str) -> str | None:
        return None


def _featured_repo() -> GithubRepo:
    return GithubRepo(
        name="demo",
        html_url="https://github.com/octo/demo",
        description="A demo",
        homepage="https://demo.example.com",
        stargazers_count=5,
        language="Python",
        topics=("featured", "python"),
    )


class TestPortfolioSite:
    def test_site_returns_documents_without_projects(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put(
            "/api/portfolio",
            json={
                **PORTFOLIO_PAYLOAD,
                "projects": [
                    {
                        "slug": "hidden",
                        "title": "Hidden",
                        "summary": "not public via site doc",
                    }
                ],
                "languages": [
                    {
                        "language": "portuguese",
                        "proficiency": "native",
                        "labels": {"en": {"name": "Portuguese"}},
                    }
                ],
            },
            headers=auth_headers,
        )

        response = api_client.get("/api/portfolio/site")
        assert response.status_code == 200, response.text
        body = response.json()
        doc = body["documents"]["en"]
        assert "projects" not in doc
        assert "filters" not in body
        assert "createdAt" not in body
        assert "updatedAt" not in body
        assert doc["basics"]["fullName"] == "Cassio"
        (language,) = doc["languages"]
        assert language["language"] == "portuguese"
        assert language["name"] == "Portuguese"
        assert language["proficiencyLabel"] == "Native"

    def test_site_resolves_languages_per_document_locale(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        languages = [
            {
                "language": "portuguese",
                "proficiency": "native",
                "labels": {
                    "en": {"name": "Portuguese", "proficiency": "Native"},
                    "pt-BR": {"name": "Português", "proficiency": "Nativo"},
                },
            }
        ]
        api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "languages": languages},
            headers=auth_headers,
        )
        api_client.put(
            "/api/portfolio",
            json={
                **PORTFOLIO_PAYLOAD,
                "locale": "pt-BR",
                "basics": {"fullName": "Cássio"},
                "languages": languages,
            },
            headers=auth_headers,
        )

        body = api_client.get("/api/portfolio/site").json()
        en = body["documents"]["en"]["languages"][0]
        pt = body["documents"]["pt-BR"]["languages"][0]
        assert en["name"] == "Portuguese"
        assert en["proficiencyLabel"] == "Native"
        assert pt["name"] == "Português"
        assert pt["proficiencyLabel"] == "Nativo"

    def test_site_requires_no_auth(self, api_client: TestClient) -> None:
        response = api_client.get("/api/portfolio/site")
        assert response.status_code == 200


class TestGithubProjects:
    def test_unconfigured_returns_503(self, api_client: TestClient) -> None:
        response = api_client.get("/api/github/projects")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "service_unavailable"

    def test_returns_normalized_projects(self, api_client: TestClient) -> None:
        service = GithubProjectsService(StubGithubSource((_featured_repo(),)), username="octo")
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service] = lambda: service
        try:
            response = api_client.get("/api/github/projects")
        finally:
            app.dependency_overrides.pop(get_github_projects_service, None)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["projects"][0]["slug"] == "demo"
        assert body["projects"][0]["repoUrl"] == "https://github.com/octo/demo"
        assert body["projects"][0]["featured"] is True
        assert "cache-control" in response.headers

    def test_upstream_failure_returns_502(self, api_client: TestClient) -> None:
        class FailingSource:
            def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
                raise GithubApiError("down")

            def get_readme(self, owner: str, repo: str) -> str | None:
                return None

        service = GithubProjectsService(FailingSource(), username="octo")
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service] = lambda: service
        try:
            response = api_client.get("/api/github/projects")
        finally:
            app.dependency_overrides.pop(get_github_projects_service, None)
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "upstream_unavailable"
