"""RemoteOK parser tests: deterministic payload -> IngestedJob (no network)."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_remoteok import parse_remoteok


def test_parse_remoteok_skips_legal_notice_and_parses_jobs() -> None:
    payload = [
        {"legal": "notice"},
        {
            "id": "123",
            "position": "Backend Engineer",
            "company": "Acme",
            "location": "Worldwide",
            "url": "/remote-jobs/123-backend",
            "description": "<p>Build <b>APIs</b></p>",
            "date": 1735689600,
            "salary_min": 80000,
            "salary_max": 120000,
        },
        {"id": None, "position": "", "company": "", "url": ""},
        "not-a-dict",
    ]
    jobs = parse_remoteok(payload)
    assert len(jobs) == 1
    job = jobs[0]
    assert job.url == "https://remoteok.com/remote-jobs/123-backend"
    assert job.title == "Backend Engineer"
    assert job.company == "Acme"
    assert job.external_id == "remoteok-123"
    assert job.remote is True
    assert job.salary_min == 80000
    assert job.salary_max == 120000
    assert job.currency == "USD"
    assert job.salary_period == SalaryPeriod.ANNUAL
    assert job.posted_at is not None
    assert job.posted_at.year == 2025
    assert "Build" in job.description
    assert "APIs" in job.description
    assert "<" not in job.description


def test_parse_remoteok_bold_terms_become_emphasized() -> None:
    payload = [
        {
            "id": "5",
            "position": "Dev",
            "company": "X",
            "location": "EU",
            "url": "https://x.co/5",
            "description": "<p>We use <b>Kubernetes</b> daily</p>",
            "date": 1700000000,
        }
    ]
    (job,) = parse_remoteok(payload)
    assert job.emphasized == ("Kubernetes",)


def test_parse_remoteok_rejects_non_list() -> None:
    with pytest.raises(ValueError, match="not a list"):
        parse_remoteok({"not": "a list"})


def test_parse_remoteok_empty_fields_skipped() -> None:
    assert parse_remoteok([{"id": 1}]) == ()


def test_parse_remoteok_maps_tags_to_slugs() -> None:
    payload = [
        {
            "id": "7",
            "position": "Dev",
            "company": "X",
            "location": "EU",
            "url": "https://x.co/7",
            "description": "d",
            "date": 1700000000,
            "tags": ["Python", "Back End Dev", "python", "!!!", 42],
        }
    ]
    (job,) = parse_remoteok(payload)
    assert job.tags == ("back-end-dev", "python")


def test_parse_remoteok_is_deterministic() -> None:
    payload = json.loads(
        '[{"id":"9","position":"Dev","company":"X","location":"EU","url":"https://x.co/9","description":"d","date":1700000000}]'
    )
    assert parse_remoteok(payload) == parse_remoteok(payload)


def test_parsers_return_ingested_job_type() -> None:
    jobs = parse_remoteok(
        [{"id": "1", "position": "P", "company": "C", "location": "L", "url": "https://x.co/1"}]
    )
    assert all(isinstance(j, IngestedJob) for j in jobs)
