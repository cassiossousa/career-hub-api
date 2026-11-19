"""Integration tests: singleton portfolio endpoint against real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import QueryCounter
from tests.integration.payloads import PORTFOLIO_PAYLOAD

pytestmark = pytest.mark.integration


class TestPortfolio:
    def test_singleton_upsert_and_get(
        self,
        integration_client: TestClient,
        auth_headers: dict[str, str],
        query_counter: QueryCounter,
    ) -> None:
        query_counter.count = 0
        put = integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        assert put.status_code == 200, put.text
        doc = put.json()
        assert doc["documents"]["en"]["basics"]["fullName"] == "Cassio"
        assert doc["filters"]["levels"] == ["mid", "senior"]
        assert doc["filters"]["remoteOnly"] is True
        assert doc["documents"]["en"]["skillGroups"][0]["category"] == "backend"
        assert query_counter.count <= 3

        # second PUT for another locale merges; same locale replaces that doc
        pt_basics = {
            "fullName": "Cassio R.",
            "headline": "Dev backend",
            "subtitle": "Faz APIs",
            "username": "cassi",
            "location": "Brasil",
        }
        updated: dict[str, object] = {
            **PORTFOLIO_PAYLOAD,
            "locale": "pt-BR",
            "basics": pt_basics,
        }
        put2 = integration_client.put("/api/portfolio", json=updated, headers=auth_headers)
        assert put2.status_code == 200
        assert put2.json()["id"] == doc["id"]
        assert set(put2.json()["documents"]) == {"en", "pt-BR"}
        assert put2.json()["documents"]["pt-BR"]["basics"]["fullName"] == "Cassio R."
        assert put2.json()["filters"]["remoteOnly"] is True

        got = integration_client.get("/api/portfolio", headers=auth_headers)
        assert got.status_code == 200
        assert got.json()["documents"]["en"]["experience"][0]["bullets"][0]["skills"] == [
            "Python",
            "FastAPI",
        ]
