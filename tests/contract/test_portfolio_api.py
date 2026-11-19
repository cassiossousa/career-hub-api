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
        assert fetched.json()["documents"]["en"]["basics"]["fullName"] == "Cassio"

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
            "fullName": "Cássio",
            "headline": "Desenvolvedor backend",
            "subtitle": "Constrói APIs",
            "username": "cassi",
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
        assert body["documents"]["pt-BR"]["basics"]["fullName"] == "Cássio"
        assert body["filters"]["remoteOnly"] is True

    def test_portfolio_rejects_extra(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.put(
            "/api/portfolio", json={**PORTFOLIO_PAYLOAD, "nope": 1}, headers=auth_headers
        )
        assert response.status_code == 422
