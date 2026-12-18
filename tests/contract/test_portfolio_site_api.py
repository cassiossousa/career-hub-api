"""Contract tests for the public portfolio site + GitHub projects reads."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from job_tracker_api.api.dependencies import (
    get_github_projects_service,
    get_github_projects_service_optional,
)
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

    def get_readme_variant(self, owner: str, repo: str, filename: str) -> str | None:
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
        assert doc["basics"]["fullName"] == "Ada"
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
                "basics": {"fullName": "Ada"},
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

    def test_site_includes_localized_projects(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "locale": "pt-BR", "basics": {"fullName": "Ada"}},
            headers=auth_headers,
        )
        service = GithubProjectsService(StubGithubSource((_featured_repo(),)), username="octo")
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service_optional] = lambda: service
        try:
            response = api_client.get("/api/portfolio/site")
        finally:
            app.dependency_overrides.pop(get_github_projects_service_optional, None)
        assert response.status_code == 200, response.text
        projects = response.json()["projects"]
        assert set(projects) == {"en", "pt-BR"}
        assert projects["en"][0]["slug"] == "demo"
        assert projects["pt-BR"][0]["repoUrl"] == "https://github.com/octo/demo"

    def test_site_projects_empty_when_github_service_absent(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service_optional] = lambda: None
        try:
            response = api_client.get("/api/portfolio/site")
        finally:
            app.dependency_overrides.pop(get_github_projects_service_optional, None)
        assert response.status_code == 200, response.text
        assert response.json()["projects"] == {}

    def test_site_projects_empty_when_github_unconfigured(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service_optional] = lambda: (
            GithubProjectsService(StubGithubSource(()), username="")
        )
        try:
            response = api_client.get("/api/portfolio/site")
        finally:
            app.dependency_overrides.pop(get_github_projects_service_optional, None)
        assert response.status_code == 200, response.text
        assert response.json()["projects"] == {}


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

    def test_projects_carry_catalog_derived_skills(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post(
            "/api/skills", json={"name": "Python", "group": "backend"}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        service = GithubProjectsService(StubGithubSource((_featured_repo(),)), username="octo")
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service] = lambda: service
        try:
            response = api_client.get("/api/github/projects")
        finally:
            app.dependency_overrides.pop(get_github_projects_service, None)
        assert response.status_code == 200, response.text
        assert response.json()["projects"][0]["skills"] == ["Python"]

    def test_upstream_failure_returns_502(self, api_client: TestClient) -> None:
        class FailingSource:
            def list_repos(self, username: str) -> tuple[GithubRepo, ...]:
                raise GithubApiError("down")

            def get_readme(self, owner: str, repo: str) -> str | None:
                return None

            def get_readme_variant(self, owner: str, repo: str, filename: str) -> str | None:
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

    def test_locale_param_selects_localized_readme(self, api_client: TestClient) -> None:
        class LocalizedSource(StubGithubSource):
            def get_readme_variant(self, owner: str, repo: str, filename: str) -> str | None:
                if filename == "README.pt-BR.md":
                    return "---\nsummary:\n  - Resumo pt-BR\n---\n"
                return None

        service = GithubProjectsService(LocalizedSource((_featured_repo(),)), username="octo")
        app = api_client.app
        assert isinstance(app, FastAPI)
        app.dependency_overrides[get_github_projects_service] = lambda: service
        try:
            en = api_client.get("/api/github/projects?locale=en")
            pt = api_client.get("/api/github/projects?locale=pt-BR")
            bad = api_client.get("/api/github/projects?locale=not a locale")
        finally:
            app.dependency_overrides.pop(get_github_projects_service, None)
        assert en.status_code == 200
        assert en.json()["projects"][0]["summary"] == []
        assert pt.status_code == 200
        assert pt.json()["projects"][0]["summary"] == ["Resumo pt-BR"]
        assert bad.status_code == 422
