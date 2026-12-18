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
        # skill_groups is derived from resume text against the catalog:
        # seed matching skills so the stored payload's curated groups are
        # replaced by derived output.
        for name in ("python", "fastapi"):
            created = integration_client.post(
                "/api/skills", json={"name": name, "group": "backend"}, headers=auth_headers
            )
            assert created.status_code == 201, created.text
        query_counter.count = 0
        put = integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        assert put.status_code == 200, put.text
        doc = put.json()
        assert doc["documents"]["en"]["basics"]["fullName"] == "Ada"
        assert doc["filters"]["levels"] == ["mid", "senior"]
        assert doc["filters"]["remoteOnly"] is True
        skill_groups = doc["documents"]["en"]["skillGroups"]
        assert [group["category"] for group in skill_groups] == ["backend"]
        assert set(skill_groups[0]["items"]) == {"python", "fastapi"}
        assert query_counter.count <= 5

        # second PUT for another locale merges; same locale replaces that doc
        pt_basics = {
            "fullName": "Ada L.",
            "headline": "Dev backend",
            "subtitle": "Faz APIs",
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
        assert put2.json()["documents"]["pt-BR"]["basics"]["fullName"] == "Ada L."
        assert put2.json()["filters"]["remoteOnly"] is True

        got = integration_client.get("/api/portfolio", headers=auth_headers)
        assert got.status_code == 200
        bullet = got.json()["documents"]["en"]["experience"][0]["bullets"][0]
        assert bullet == {"text": "Built APIs in Python and FastAPI"}
