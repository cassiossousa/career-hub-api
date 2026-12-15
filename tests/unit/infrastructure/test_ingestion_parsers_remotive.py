"""Parser tests for the Remotive remote-jobs API (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_remotive import parse_remotive


def _job(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": 42,
        "url": "https://remotive.com/remote-jobs/dev-42",
        "title": "Backend Engineer",
        "company_name": "Acme",
        "candidate_required_location": "Worldwide",
        "description": "<p>Build <b>APIs</b></p>",
        "publication_date": "2026-11-29T18:56:57",
        "category": "Software Development",
        "tags": ["python", "fastapi", "AWS"],
    }
    base.update(overrides)
    return base


def test_parse_remotive_maps_fields() -> None:
    (job,) = parse_remotive({"jobs": [_job()]})
    assert job.url == "https://remotive.com/remote-jobs/dev-42"
    assert job.title == "Backend Engineer"
    assert job.company == "Acme"
    assert job.location == "Worldwide"
    assert job.external_id == "remotive-42"
    assert job.remote is True
    assert job.posted_at is not None
    assert job.posted_at.year == 2026
    assert "Build" in job.description
    assert "<" not in job.description
    assert "python" in job.tags
    assert "aws" in job.tags
    assert "software-development" in job.tags


def test_parse_remotive_bold_terms_become_emphasized() -> None:
    (job,) = parse_remotive({"jobs": [_job()]})
    assert job.emphasized == ("APIs",)


def test_parse_remotive_salary_field() -> None:
    (job,) = parse_remotive({"jobs": [_job(salary="$150k - $200k per year")]})
    assert job.salary_min == 150000
    assert job.salary_max == 200000
    assert job.currency == "USD"
    assert job.salary_period == SalaryPeriod.ANNUAL


def test_parse_remotive_unparseable_salary_stays_empty() -> None:
    (job,) = parse_remotive({"jobs": [_job(salary="Competitive")]})
    assert job.salary_min is None
    assert job.salary_max is None
    assert job.currency is None
    assert job.salary_period is None


def test_parse_remotive_location_falls_back_to_remote() -> None:
    (job,) = parse_remotive({"jobs": [_job(candidate_required_location="")]})
    assert job.location == "Remote"


def test_parse_remotive_skips_items_missing_required_fields() -> None:
    payload = {
        "jobs": [
            {"id": 1},
            _job(url=""),
            _job(title=""),
            _job(company_name=""),
            "not-a-dict",
            _job(id=7),
        ]
    }
    jobs = parse_remotive(payload)
    assert [j.external_id for j in jobs] == ["remotive-7"]


def test_parse_remotive_rejects_non_object() -> None:
    with pytest.raises(ValueError, match="not an object"):
        parse_remotive(["not", "a", "dict"])


def test_parse_remotive_rejects_missing_jobs_list() -> None:
    with pytest.raises(ValueError, match="no jobs list"):
        parse_remotive({"job-count": 0})


def test_parse_remotive_empty_jobs() -> None:
    assert parse_remotive({"jobs": []}) == ()


def test_parse_remotive_is_deterministic() -> None:
    payload = {"jobs": [_job()]}
    assert parse_remotive(payload) == parse_remotive(payload)
