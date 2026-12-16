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
