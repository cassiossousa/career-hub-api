"""Unit tests for job wire<->domain mappers in api.schemas.jobs."""

from __future__ import annotations

from job_tracker_api.api.schemas.jobs import (
    JobCreate,
    JobPatch,
    job_create_to_draft,
    job_patch_to_domain,
)
from job_tracker_api.domain.job_documents import JobPatch as DomainJobPatch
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


def _full_patch() -> DomainJobPatch:
    return job_patch_to_domain(
        JobPatch.model_validate(
            {
                "title": "Senior Backend",
                "company": "Globex",
                "location": "Berlin",
                "contractType": "CLT",
                "description": " desc ",
                "remote": True,
                "salaryMin": 9000,
                "salaryMax": 14000,
                "currency": "eur",
                "salaryPeriod": "monthly",
                "postedAt": "2026-03-04T05:06:07Z",
                "requirements": [{"text": "Kafka", "classification": "proven"}],
                "tags": ["go"],
                "filterResult": "passed",
                "area": "backend",
                "level": "senior",
            }
        )
    )


def test_job_patch_to_domain_maps_scalar_fields() -> None:
    from datetime import UTC, datetime

    from job_tracker_api.domain.jobs import SalaryPeriod

    patch = _full_patch()
    assert patch.title == "Senior Backend"
    assert patch.company == "Globex"
    assert patch.location == "Berlin"
    assert patch.contract_type == "CLT"
    assert patch.description == "desc"
    assert patch.remote is True
    assert patch.salary_min == 9000
    assert patch.salary_max == 14000
    assert patch.currency == "EUR"
    assert patch.salary_period is SalaryPeriod.MONTHLY
    assert patch.posted_at == datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


def test_job_patch_to_domain_maps_collection_and_enum_fields() -> None:
    from job_tracker_api.domain.job_documents import Requirement
    from job_tracker_api.domain.jobs import JobArea, JobFilterResult, JobLevel

    patch = _full_patch()
    assert patch.requirements == (
        Requirement(
            text="Kafka",
            classification=RequirementClassification.PROVEN,
            weight=5,
        ),
    )
    assert patch.tags == ("go",)
    assert patch.filter_result is JobFilterResult.PASSED
    assert patch.area is JobArea.BACKEND
    assert patch.level is JobLevel.SENIOR


def test_job_patch_to_domain_empty_body_leaves_everything_unset() -> None:
    patch = job_patch_to_domain(JobPatch.model_validate({}))
    assert patch.title is None
    assert patch.remote is None
    assert patch.salary_min is None
    assert patch.currency is None
    assert patch.posted_at is None
    assert patch.requirements is None
    assert patch.tags is None
    assert patch.filter_result is None
    assert patch.area is None
    assert patch.level is None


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
