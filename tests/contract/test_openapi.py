"""Contract tests for the OpenAPI document and docs endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_documents_health_and_readyz(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    assert "/api/health" in spec["paths"]
    assert "get" in spec["paths"]["/api/health"]
    assert "/api/readyz" in spec["paths"]
    assert "get" in spec["paths"]["/api/readyz"]
    for path in ("/api/jobs", "/api/jobs/stats", "/api/applications", "/api/portfolio"):
        assert path in spec["paths"]
    assert "/api/messages" not in spec["paths"]


def test_docs_enabled_outside_production(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200


def test_openapi_properties_are_typed(client: TestClient) -> None:
    """Every component property must declare a JSON type.

    Regression guard: ApiModel's wildcard ``field_serializer`` once had an
    ``-> object`` return annotation, which pydantic used as the serialization
    schema for every field — FastAPI then emitted ``{}``/title-only property
    schemas and the spec became useless for client codegen. ``{}`` or a
    title-only schema means "any type" and silently hides contract drift.
    """
    spec = client.get("/openapi.json").json()
    offenders = [
        offender
        for name, schema in spec["components"]["schemas"].items()
        for offender in _untyped_properties(name, schema)
    ]
    assert offenders == []


def _untyped_properties(schema_name: str, schema: object) -> list[str]:
    if not isinstance(schema, dict):
        return []
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return []
    return [
        f"{schema_name}.{prop_name}"
        for prop_name, prop_schema in properties.items()
        if isinstance(prop_schema, dict) and (prop_schema == {} or set(prop_schema) <= {"title"})
    ]


def test_match_rank_documents_not_found(client: TestClient) -> None:
    """Regression: ``POST /api/match/rank`` returns 404 for unknown
    applications/job ids, so the spec must document it (Schemathesis ST103)."""
    spec = client.get("/openapi.json").json()
    responses = spec["paths"]["/api/match/rank"]["post"]["responses"]
    assert "404" in responses


def test_openapi_job_response_enum_refs(client: TestClient) -> None:
    """Spot-check that enum/object fields resolve to component $refs."""
    spec = client.get("/openapi.json").json()
    props = spec["components"]["schemas"]["JobResponse"]["properties"]
    assert props["area"] == {"$ref": "#/components/schemas/JobArea"}
    assert props["source"] == {"$ref": "#/components/schemas/JobSource"}
    assert props["level"] == {"$ref": "#/components/schemas/JobLevel"}
    closed_at = props["closedAt"]
    assert closed_at["anyOf"] == [
        {"format": "date-time", "type": "string"},
        {"type": "null"},
    ]


def test_job_source_enum_is_extensible(client: TestClient) -> None:
    """JobSource grows with each new board; the schema must declare
    ``x-extensible-enum`` so oasdiff does not flag member additions as
    breaking response changes."""
    spec = client.get("/openapi.json").json()
    assert spec["components"]["schemas"]["JobSource"]["x-extensible-enum"] is True
