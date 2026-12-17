"""Unit tests for job wire<->domain mappers in api.schemas.jobs."""

from __future__ import annotations

from job_tracker_api.api.schemas.jobs import (
    JobCreate,
    JobPatch,
    job_create_to_draft,
    job_patch_to_domain,
)
from job_tracker_api.domain.job_requirements import RequirementClassification


def _create_body(**overrides: object) -> JobCreate:
    payload: dict[str, object] = {
        "source": "manual",
        "url": "https://example.com/jobs/1",
        "title": "Backend Dev",
        "company": "Acme",
        "location": "Remote",
        "area": "backend",
        "level": "mid",
    }
    payload.update(overrides)
    return JobCreate.model_validate(payload)


def test_job_create_to_draft_maps_requirements_and_dates() -> None:
    body = _create_body(
        requirements=[{"text": "Python", "classification": "partial", "weight": 4}],
        posted_at="2026-01-02T03:04:05Z",
        tags=["Backend-Dev"],
    )
    draft = job_create_to_draft(body)
    assert draft.title == "Backend Dev"
    assert len(draft.requirements) == 1
    requirement = draft.requirements[0]
    assert requirement.text == "Python"
    assert requirement.classification is RequirementClassification.PARTIAL
    assert requirement.weight == 4
    assert draft.posted_at is not None
    assert draft.tags == ("backend-dev",)


def test_job_patch_to_domain_only_sets_provided_fields() -> None:
    patch = job_patch_to_domain(JobPatch.model_validate({"title": "New Title"}))
    assert patch.title == "New Title"
    assert patch.location is None
    assert patch.requirements is None


def test_job_patch_to_domain_clears_requirements() -> None:
    patch = job_patch_to_domain(JobPatch.model_validate({"requirements": [], "posted_at": None}))
    assert patch.requirements == ()
    assert patch.posted_at is None


def test_job_note_schemas_validate_wire_shape() -> None:
    from job_tracker_api.api.schemas.jobs import (
        JobNoteCreate,
        JobNoteListResponse,
        JobNoteResponse,
    )

    create = JobNoteCreate.model_validate({"body": "  hi  "})
    assert create.body == "  hi  "

    from datetime import UTC, datetime

    response = JobNoteResponse.model_validate(
        {"id": 1, "jobId": 2, "body": "hi", "createdAt": datetime(2026, 1, 1, tzinfo=UTC)}
    )
    assert response.job_id == 2
    assert response.created_at is not None

    listing = JobNoteListResponse.model_validate({"notes": (response,)})
    assert len(listing.notes) == 1


def test_job_note_create_rejects_empty_and_overlong_body() -> None:
    import pytest
    from pydantic import ValidationError

    from job_tracker_api.api.schemas.jobs import JobNoteCreate

    with pytest.raises(ValidationError):
        JobNoteCreate.model_validate({"body": ""})
    with pytest.raises(ValidationError):
        JobNoteCreate.model_validate({"body": "x" * 5001})
