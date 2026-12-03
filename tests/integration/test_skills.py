"""Integration tests: technical-skill catalog + derivation on real PostgreSQL."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.integration.payloads import PORTFOLIO_PAYLOAD, RESUME_PAYLOAD, create_job

pytestmark = pytest.mark.integration

_RESUME_WITH_SKILLS = {
    **RESUME_PAYLOAD,
    "experience": [
        {
            "company": "Acme",
            "role": "Software Engineer",
            "start": "2023-01",
            "bullets": [{"text": "Built APIs", "skills": ["Python", "FastAPI"]}],
        }
    ],
    "projects": [
        {
            "slug": "api",
            "title": "API Service",
            "summary": "REST API",
            "technologies": ["PostgreSQL"],
        }
    ],
}


def _seed_devops_skill(client: TestClient, auth_headers: dict[str, str]) -> object:
    skill = client.post(
        "/api/skills", json={"name": "kubernetes", "group": "devops"}, headers=auth_headers
    )
    assert skill.status_code == 201, skill.text
    skill_id: object = skill.json()["id"]
    return skill_id


def _assert_group_rename_and_delete_guard(
    client: TestClient, auth_headers: dict[str, str], skill_id: object
) -> None:
    renamed = client.patch(
        "/api/skill-groups/devops", json={"name": "infrastructure"}, headers=auth_headers
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["skillCount"] == 1
    moved = client.get(f"/api/skills/{skill_id}", headers=auth_headers).json()
    assert moved["group"] == "infrastructure"

    blocked = client.delete("/api/skill-groups/infrastructure", headers=auth_headers)
    assert blocked.status_code == 409

    assert client.delete(f"/api/skills/{skill_id}", headers=auth_headers).status_code == 204
    assert (
        client.delete("/api/skill-groups/infrastructure", headers=auth_headers).status_code == 204
    )


class TestSkills:
    def test_crud_roundtrip(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        baseline = integration_client.get("/api/skills", headers=auth_headers).json()["total"]
        created = integration_client.post(
            "/api/skills", json={"name": "python", "group": "backend"}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        skill = created.json()
        assert skill["name"] == "python"
        assert skill["group"] == "backend"

        dup = integration_client.post(
            "/api/skills", json={"name": "Python", "group": "backend"}, headers=auth_headers
        )
        assert dup.status_code == 409

        patched = integration_client.patch(
            f"/api/skills/{skill['id']}",
            json={"group": "databases"},
            headers=auth_headers,
        )
        assert patched.status_code == 200
        assert patched.json()["group"] == "databases"

        listed = integration_client.get(
            "/api/skills", params={"group": "databases"}, headers=auth_headers
        )
        assert listed.json()["total"] == 1

        assert (
            integration_client.delete(
                f"/api/skills/{skill['id']}", headers=auth_headers
            ).status_code
            == 204
        )
        total = integration_client.get("/api/skills", headers=auth_headers).json()["total"]
        assert total == baseline

    def test_labels_persist(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        created = integration_client.post(
            "/api/skills",
            json={
                "name": "react",
                "group": "frontend",
                "labels": {"en": "React", "pt-BR": "React"},
            },
            headers=auth_headers,
        )
        assert created.status_code == 201, created.text
        skill_id = created.json()["id"]

        patched = integration_client.patch(
            f"/api/skills/{skill_id}",
            json={"labels": {"pt-BR": "React.js"}},
            headers=auth_headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["labels"] == {"pt-BR": "React.js"}

        fetched = integration_client.get(f"/api/skills/{skill_id}", headers=auth_headers)
        assert fetched.json()["labels"] == {"pt-BR": "React.js"}

        put = integration_client.put(
            "/api/skill-group-labels/frontend",
            json={"labels": {"en": "Frontend", "pt-BR": "Front-end"}},
            headers=auth_headers,
        )
        assert put.status_code == 200, put.text
        groups = integration_client.get("/api/skill-group-labels", headers=auth_headers).json()[
            "groups"
        ]
        by_group = {group["group"]: group for group in groups}
        assert by_group["frontend"]["labels"] == {
            "en": "Frontend",
            "pt-BR": "Front-end",
        }
        assert by_group["backend"]["labels"] == {}

    def test_derivation_against_resume(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        for name, group in (
            ("python", "backend"),
            ("fastapi", "backend"),
            ("postgresql", "databases"),
        ):
            response = integration_client.post(
                "/api/skills", json={"name": name, "group": group}, headers=auth_headers
            )
            assert response.status_code == 201, response.text

        job = create_job(integration_client, auth_headers)
        app = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        ).json()
        put = integration_client.put(
            f"/api/applications/{app['id']}/resume",
            json=_RESUME_WITH_SKILLS,
            headers=auth_headers,
        )
        assert put.status_code == 200, put.text

        derived = integration_client.get(
            f"/api/applications/{app['id']}/resume/skills", headers=auth_headers
        )
        assert derived.status_code == 200, derived.text
        body = derived.json()
        groups = {group["category"]: group for group in body["groups"]}
        assert set(groups) == {"backend", "databases"}
        backend_names = {item["name"] for item in groups["backend"]["items"]}
        assert backend_names == {"python", "fastapi"}
        assert groups["databases"]["items"][0]["name"] == "postgresql"
        assert groups["databases"]["items"][0]["evidence"][0]["source"] == "project"
        assert body["unmatched"] == []

    def test_group_lifecycle_and_delete_guard(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        groups = integration_client.get("/api/skill-groups", headers=auth_headers)
        assert groups.status_code == 200, groups.text
        assert [g["name"] for g in groups.json()["groups"]] == [
            "frontend",
            "backend",
            "databases",
            "distributed",
            "cloud",
            "testing",
            "ai-tools",
        ]

        created = integration_client.post(
            "/api/skill-groups", json={"name": "devops"}, headers=auth_headers
        )
        assert created.status_code == 201, created.text
        assert created.json()["position"] == len(groups.json()["groups"])

        dup = integration_client.post(
            "/api/skill-groups", json={"name": "devops"}, headers=auth_headers
        )
        assert dup.status_code == 409

        skill_id = _seed_devops_skill(integration_client, auth_headers)
        _assert_group_rename_and_delete_guard(integration_client, auth_headers, skill_id)

    def test_derivation_without_resume_404(
        self, integration_client: TestClient, auth_headers: dict[str, str]
    ) -> None:
        integration_client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=auth_headers)
        job = create_job(integration_client, auth_headers, externalId="gupy-999")
        app = integration_client.post(
            "/api/applications", json={"jobId": job["id"]}, headers=auth_headers
        ).json()
        response = integration_client.get(
            f"/api/applications/{app['id']}/resume/skills", headers=auth_headers
        )
        assert response.status_code == 404
