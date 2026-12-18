"""Contract tests for the technical-skill catalog and derivation endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD, create_skill, seed_resume


class TestSkillsCrud:
    def test_crud_and_group_filter(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = create_skill(api_client, auth_headers, "  React ", "frontend")
        assert created["name"] == "React"
        assert created["group"] == "frontend"

        create_skill(api_client, auth_headers, "postgres", "databases")

        all_skills = api_client.get("/api/skills", headers=auth_headers).json()
        assert all_skills["total"] == 2

        frontend = api_client.get(
            "/api/skills", params={"group": "frontend"}, headers=auth_headers
        ).json()
        assert frontend["total"] == 1
        assert frontend["skills"][0]["name"] == "React"

        patched = api_client.patch(
            f"/api/skills/{created['id']}",
            json={"group": "backend"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["group"] == "backend"
        assert patched.json()["name"] == "React"

        assert (
            api_client.delete(f"/api/skills/{created['id']}", headers=auth_headers).status_code
            == 204
        )
        assert api_client.get("/api/skills", headers=auth_headers).json()["total"] == 1

    def test_duplicate_name_conflicts(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        create_skill(api_client, auth_headers, "react", "frontend")
        dup = api_client.post(
            "/api/skills", json={"name": "React", "group": "backend"}, headers=auth_headers
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "conflict"

    def test_validation_and_not_found(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        bad_group = api_client.post(
            "/api/skills", json={"name": "x", "group": "nope"}, headers=auth_headers
        )
        assert bad_group.status_code == 422

        extra = api_client.post(
            "/api/skills",
            json={"name": "x", "group": "frontend", "bogus": 1},
            headers=auth_headers,
        )
        assert extra.status_code == 422

        assert api_client.get("/api/skills/9999", headers=auth_headers).status_code == 404
        assert (
            api_client.patch(
                "/api/skills/9999", json={"name": "y"}, headers=auth_headers
            ).status_code
            == 404
        )

    def test_requires_auth(self, api_client: TestClient) -> None:
        assert api_client.get("/api/skills").status_code == 401

    def test_skill_labels_create_patch_and_read(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = api_client.post(
            "/api/skills",
            json={
                "name": "react",
                "group": "frontend",
                "labels": {"en": "React", "pt-BR": "React", "fr": "  "},
            },
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        assert created.json()["labels"] == {"en": "React", "pt-BR": "React"}

        patched = api_client.patch(
            f"/api/skills/{created.json()['id']}",
            json={"labels": {"pt-BR": "React.js"}},
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["labels"] == {"pt-BR": "React.js"}

        listed = api_client.get("/api/skills", headers=auth_headers).json()
        assert listed["skills"][0]["labels"] == {"pt-BR": "React.js"}

    def test_skill_labels_reject_invalid_locale(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = create_skill(api_client, auth_headers, "react", "frontend")
        response = api_client.patch(
            f"/api/skills/{created['id']}",
            json={"labels": {"not a locale": "x"}},
            headers=auth_headers,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


class TestSkillsDerivation:
    def test_derives_grouped_section_with_evidence(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        create_skill(api_client, auth_headers, "react", "frontend")
        create_skill(api_client, auth_headers, "postgres", "databases")
        create_skill(api_client, auth_headers, "fastapi", "backend")
        app_id = seed_resume(api_client, auth_headers)

        response = api_client.get(f"/api/applications/{app_id}/resume/skills", headers=auth_headers)
        assert response.status_code == 200, response.text
        body = response.json()

        groups = {group["category"]: group for group in body["groups"]}
        assert set(groups) == {"frontend", "databases", "backend"}

        react = groups["frontend"]["items"][0]
        assert react["name"] == "react"
        assert react["evidence"][0]["source"] == "experience"
        assert react["evidence"][0]["label"] == "Acme — Engineer"
        assert react["evidence"][0]["text"] == "Built the dashboard in React"

        fastapi = groups["backend"]["items"][0]
        assert fastapi["evidence"][0]["source"] == "project"
        assert fastapi["evidence"][0]["label"] == "API Service"

        # Text that matches no catalog skill simply produces no group.
        assert "unmatched" not in body

    def test_derivation_without_resume_404(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        job = api_client.post("/api/jobs", json=JOB_PAYLOAD, headers=auth_headers).json()
        app = api_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        ).json()
        response = api_client.get(
            f"/api/applications/{app['id']}/resume/skills", headers=auth_headers
        )
        assert response.status_code == 404
