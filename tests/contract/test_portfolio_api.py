"""Contract tests for the singleton portfolio endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import PORTFOLIO_PAYLOAD


class TestPortfolio:
    def test_portfolio_roundtrip(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        fetched = api_client.get("/api/portfolio", headers=auth_headers)
        assert fetched.status_code == 200
        assert fetched.json()["documents"]["en"]["basics"]["fullName"] == "Ada"

        updated = api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "filters": {"remoteOnly": True}},
            headers=auth_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["filters"]["remoteOnly"] is True

    def test_portfolio_merges_locales_and_preserves_filters(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "filters": {"remoteOnly": True}},
            headers=auth_headers,
        )
        # second locale PUT without filters keeps the stored rules
        pt_basics = {
            "fullName": "Ada",
            "headline": "Desenvolvedor backend",
            "subtitle": "Constrói APIs",
            "location": "Brasil",
        }
        pt = api_client.put(
            "/api/portfolio",
            json={**PORTFOLIO_PAYLOAD, "locale": "pt-BR", "basics": pt_basics},
            headers=auth_headers,
        )
        assert pt.status_code == 200, pt.text
        body = pt.json()
        assert set(body["documents"]) == {"en", "pt-BR"}
        assert body["documents"]["pt-BR"]["basics"]["fullName"] == "Ada"
        assert body["filters"]["remoteOnly"] is True

    def test_portfolio_ignores_curated_skill_groups(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # ``skillGroups`` is derived output: request values are ignored and
        # the response carries groups derived from resume text (empty here —
        # the fake catalog has no skills).
        payload = {
            **PORTFOLIO_PAYLOAD,
            "skillGroups": [{"category": "Not A Slug", "items": ["Python"]}],
        }
        rejected = api_client.put("/api/portfolio", json=payload, headers=auth_headers)
        assert rejected.status_code == 422

        payload["skillGroups"] = [{"category": "Back-End", "items": ["Python"]}]
        response = api_client.put("/api/portfolio", json=payload, headers=auth_headers)
        assert response.status_code == 200
        doc = response.json()["documents"]["en"]
        assert doc["skillGroups"] == []

    def test_portfolio_basics_requires_only_identity(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put(
            "/api/portfolio",
            json={
                "locale": "en",
                "basics": {"fullName": "Ada"},
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        basics = response.json()["documents"]["en"]["basics"]
        assert basics["fullName"] == "Ada"
        assert basics["headline"] is None
        assert basics["subtitle"] is None
        assert basics["location"] is None

    def test_portfolio_summary_roundtrip(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        payload = {**PORTFOLIO_PAYLOAD, "summary": "  Builds reliable APIs  "}
        updated = api_client.put("/api/portfolio", json=payload, headers=auth_headers)
        assert updated.status_code == 200, updated.text
        assert updated.json()["documents"]["en"]["summary"] == "Builds reliable APIs"

        # Omitting summary keeps the field optional and defaults to "".
        minimal = api_client.put(
            "/api/portfolio",
            json={"locale": "en", "basics": {"fullName": "Ada"}},
            headers=auth_headers,
        )
        assert minimal.status_code == 200, minimal.text
        assert minimal.json()["documents"]["en"]["summary"] == ""

    def test_portfolio_rejects_extra(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put(
            "/api/portfolio", json={**PORTFOLIO_PAYLOAD, "nope": 1}, headers=auth_headers
        )
        assert response.status_code == 422

    def test_portfolio_languages_roundtrip(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        payload = {
            **PORTFOLIO_PAYLOAD,
            "languages": [
                {
                    "language": "portuguese",
                    "proficiency": "native",
                    "labels": {
                        "pt-BR": {"name": "Português", "proficiency": "Nativo"},
                        "en": {"name": "Portuguese"},
                    },
                },
                {"language": "english", "proficiency": "c1"},
            ],
        }
        updated = api_client.put("/api/portfolio", json=payload, headers=auth_headers)
        assert updated.status_code == 200, updated.text
        languages = updated.json()["documents"]["en"]["languages"]
        assert [item["language"] for item in languages] == ["portuguese", "english"]
        assert languages[0]["labels"]["pt-BR"]["proficiency"] == "Nativo"

        fetched = api_client.get("/api/portfolio", headers=auth_headers)
        assert fetched.status_code == 200
        assert len(fetched.json()["documents"]["en"]["languages"]) == 2

    def test_public_languages_requires_no_auth_and_resolves_locale(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        # Seed has no languages -> empty list, not 404.
        empty = api_client.get("/api/portfolio/languages")
        assert empty.status_code == 200
        assert empty.json() == {"languages": []}

        api_client.put(
            "/api/portfolio",
            json={
                **PORTFOLIO_PAYLOAD,
                "languages": [
                    {
                        "language": "portuguese",
                        "proficiency": "native",
                        "labels": {
                            "pt-BR": {"name": "Português", "proficiency": "Nativo"},
                            "en": {"name": "Portuguese", "proficiency": "Native"},
                        },
                    }
                ],
            },
            headers=auth_headers,
        )

        pt = api_client.get("/api/portfolio/languages", params={"locale": "pt-BR"})
        assert pt.status_code == 200, pt.text
        (entry,) = pt.json()["languages"]
        assert entry["language"] == "portuguese"
        assert entry["proficiency"] == "native"
        assert entry["name"] == "Português"
        assert entry["proficiencyLabel"] == "Nativo"

        en = api_client.get("/api/portfolio/languages", params={"locale": "en"})
        (entry,) = en.json()["languages"]
        assert entry["name"] == "Portuguese"
        assert entry["proficiencyLabel"] == "Native"

    def test_languages_accept_free_text_proficiency(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put(
            "/api/portfolio",
            json={
                **PORTFOLIO_PAYLOAD,
                "languages": [
                    {"language": "spanish", "proficiency": "DELE B2"},
                    {"language": "french", "proficiency": "   "},
                ],
            },
            headers=auth_headers,
        )
        # Blank proficiency is rejected by the domain (422), so use a valid set.
        assert response.status_code == 422

        response = api_client.put(
            "/api/portfolio",
            json={
                **PORTFOLIO_PAYLOAD,
                "languages": [{"language": "spanish", "proficiency": "DELE B2"}],
            },
            headers=auth_headers,
        )
        assert response.status_code == 200, response.text
        (entry,) = response.json()["documents"]["en"]["languages"]
        assert entry["proficiency"] == "DELE B2"

        public = api_client.get("/api/portfolio/languages")
        (resolved,) = public.json()["languages"]
        assert resolved["proficiency"] == "DELE B2"
        # Non-canonical text renders verbatim rather than humanized.
        assert resolved["proficiencyLabel"] == "DELE B2"

    def test_public_languages_rejects_bad_locale(self, api_client: TestClient) -> None:
        response = api_client.get("/api/portfolio/languages", params={"locale": "not a locale!"})
        assert response.status_code == 422
