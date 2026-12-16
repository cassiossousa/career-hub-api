"""Contract tests for skill-group CRUD and group-label endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import create_skill


class TestSkillGroupLabels:
    def test_lists_all_groups_then_replaces_labels(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        initial = api_client.get("/api/skill-group-labels", headers=auth_headers)
        assert initial.status_code == 200, initial.text
        groups = initial.json()["groups"]
        assert len(groups) == 6
        assert all(group["labels"] == {} for group in groups)

        updated = api_client.put(
            "/api/skill-group-labels/frontend",
            json={"labels": {"en": "Frontend", "pt-BR": "Front-end"}},
            headers=auth_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json() == {
            "group": "frontend",
            "labels": {"en": "Frontend", "pt-BR": "Front-end"},
        }

        listed = api_client.get("/api/skill-group-labels", headers=auth_headers).json()
        by_group = {group["group"]: group for group in listed["groups"]}
        assert by_group["frontend"]["labels"] == {
            "en": "Frontend",
            "pt-BR": "Front-end",
        }
        assert by_group["backend"]["labels"] == {}

    def test_put_replaces_and_validates(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        api_client.put(
            "/api/skill-group-labels/backend",
            json={"labels": {"en": "Backend"}},
            headers=auth_headers,
        )
        cleared = api_client.put(
            "/api/skill-group-labels/backend",
            json={"labels": {}},
            headers=auth_headers,
        )
        assert cleared.status_code == 200
        assert cleared.json()["labels"] == {}

        bad_locale = api_client.put(
            "/api/skill-group-labels/cloud",
            json={"labels": {"!!": "x"}},
            headers=auth_headers,
        )
        assert bad_locale.status_code == 422

        unknown_group = api_client.put(
            "/api/skill-group-labels/alchemy",
            json={"labels": {}},
            headers=auth_headers,
        )
        assert unknown_group.status_code == 404

        malformed_group = api_client.put(
            "/api/skill-group-labels/not_a_group",
            json={"labels": {}},
            headers=auth_headers,
        )
        assert malformed_group.status_code == 422

        assert api_client.get("/api/skill-group-labels").status_code == 401


class TestSkillGroups:
    def test_lists_seeded_groups(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        response = api_client.get("/api/skill-groups", headers=auth_headers)
        assert response.status_code == 200, response.text
        groups = response.json()["groups"]
        assert [group["name"] for group in groups] == [
            "frontend",
            "backend",
            "databases",
            "distributed",
            "cloud",
            "testing",
        ]
        assert all(group["skillCount"] == 0 for group in groups)

    def test_create_rename_delete_lifecycle(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post(
            "/api/skill-groups", json={"name": " Data-Engineering "}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        assert created.json()["name"] == "data-engineering"
        assert created.json()["position"] == 6

        duplicate = api_client.post(
            "/api/skill-groups", json={"name": "data-engineering"}, headers=auth_headers
        )
        assert duplicate.status_code == 409

        malformed = api_client.post(
            "/api/skill-groups", json={"name": "Not A Group"}, headers=auth_headers
        )
        assert malformed.status_code == 422

        skill = create_skill(api_client, auth_headers, "dbt", "data-engineering")
        assert skill["group"] == "data-engineering"

        renamed = api_client.patch(
            "/api/skill-groups/data-engineering",
            json={"name": "analytics"},
            headers=auth_headers,
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["name"] == "analytics"
        assert renamed.json()["skillCount"] == 1

        moved = api_client.get(f"/api/skills/{skill['id']}", headers=auth_headers).json()
        assert moved["group"] == "analytics"

        blocked = api_client.delete("/api/skill-groups/analytics", headers=auth_headers)
        assert blocked.status_code == 409

        assert (
            api_client.delete(f"/api/skills/{skill['id']}", headers=auth_headers).status_code == 204
        )
        assert (
            api_client.delete("/api/skill-groups/analytics", headers=auth_headers).status_code
            == 204
        )
        assert (
            api_client.delete("/api/skill-groups/analytics", headers=auth_headers).status_code
            == 404
        )

    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/skill-groups").status_code == 401
