"""Contract tests for the technical-skill catalog and derivation endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.contract.conftest import JOB_PAYLOAD, PORTFOLIO_PAYLOAD

_RESUME_PAYLOAD = {
    "locale": "en",
    "summary": "Tailored resume",
    "basics": PORTFOLIO_PAYLOAD["basics"],
    "experience": [
        {
            "company": "Acme",
            "role": "Engineer",
            "start": "2023-01",
            "bullets": [
                {"text": "Built the dashboard", "skills": ["React", "Figma"]},
                {"text": "Modeled data", "skills": ["Postgres"]},
            ],
        }
    ],
    "projects": [
        {
            "slug": "api",
            "title": "API Service",
            "summary": "REST API",
            "technologies": ["FastAPI"],
        }
    ],
}


def _create_skill(
    client: TestClient, headers: dict[str, str], name: str, group: str
) -> dict[str, object]:
    response = client.post("/api/skills", json={"name": name, "group": group}, headers=headers)
    assert response.status_code == 201, response.text
    skill: dict[str, object] = response.json()
    return skill


def _seed_resume(client: TestClient, headers: dict[str, str]) -> int:
    job = client.post("/api/jobs", json=JOB_PAYLOAD, headers=headers).json()
    app = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers).json()
    response = client.put(
        f"/api/applications/{app['id']}/resume", json=_RESUME_PAYLOAD, headers=headers
    )
    assert response.status_code == 200, response.text
    app_id: int = app["id"]
    return app_id


class TestSkillsCrud:
    def test_crud_and_group_filter(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = _create_skill(api_client, auth_headers, "  React ", "frontend")
        assert created["name"] == "React"
        assert created["group"] == "frontend"

        _create_skill(api_client, auth_headers, "postgres", "databases")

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
        _create_skill(api_client, auth_headers, "react", "frontend")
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
        created = _create_skill(api_client, auth_headers, "react", "frontend")
        response = api_client.patch(
            f"/api/skills/{created['id']}",
            json={"labels": {"not a locale": "x"}},
            headers=auth_headers,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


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

        bad_group = api_client.put(
            "/api/skill-group-labels/nope",
            json={"labels": {}},
            headers=auth_headers,
        )
        assert bad_group.status_code == 422

        assert api_client.get("/api/skill-group-labels").status_code == 401


class TestSkillsDerivation:
    def test_derives_grouped_section_with_evidence(
        self, api_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        _create_skill(api_client, auth_headers, "react", "frontend")
        _create_skill(api_client, auth_headers, "postgres", "databases")
        _create_skill(api_client, auth_headers, "fastapi", "backend")
        app_id = _seed_resume(api_client, auth_headers)

        response = api_client.get(f"/api/applications/{app_id}/resume/skills", headers=auth_headers)
        assert response.status_code == 200, response.text
        body = response.json()

        groups = {group["category"]: group for group in body["groups"]}
        assert set(groups) == {"frontend", "databases", "backend"}

        react = groups["frontend"]["items"][0]
        assert react["name"] == "react"
        assert react["evidence"][0]["source"] == "experience"
        assert react["evidence"][0]["label"] == "Acme — Engineer"
        assert react["evidence"][0]["text"] == "Built the dashboard"

        fastapi = groups["backend"]["items"][0]
        assert fastapi["evidence"][0]["source"] == "project"
        assert fastapi["evidence"][0]["label"] == "API Service"

        # "Figma" is tagged on a bullet but absent from the catalog.
        assert body["unmatched"] == ["Figma"]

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
