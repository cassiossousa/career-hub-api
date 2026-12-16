"""Parser tests for SerpApi google_jobs responses (pure, no network)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_google import (
    google_jobs_next_token,
    parse_google_jobs,
)

NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)


def _job(job_id: str, **overrides: object) -> dict[str, object]:
    job: dict[str, object] = {
        "job_id": job_id,
        "title": "Backend Engineer",
        "company_name": "Acme",
        "location": "São Paulo, SP",
        "description": "Build APIs",
        "apply_options": [{"title": "Acme", "link": "https://acme.com/jobs/1"}],
        "share_link": "https://www.google.com/search?ibp=htl;jobs&x=1",
    }
    job.update(overrides)
    return job


def _page(*jobs: object) -> dict[str, object]:
    return {"jobs_results": list(jobs)}


def _parse(payload: object) -> tuple[IngestedJob, ...]:
    return parse_google_jobs(payload, now=NOW)


class TestParseGoogleJobs:
    def test_maps_posting_fields(self) -> None:
        (item,) = _parse(_page(_job("j1")))
        assert item.url == "https://acme.com/jobs/1"
        assert item.title == "Backend Engineer"
        assert item.company == "Acme"
        assert item.location == "São Paulo, SP"
        assert item.external_id == "google:j1"
        assert item.remote is False

    def test_accepts_jobs_envelope(self) -> None:
        payload = {"jobs_results": {"jobs": [_job("j2")]}}
        (item,) = _parse(payload)
        assert item.external_id == "google:j2"

    def test_falls_back_to_share_link_without_apply_options(self) -> None:
        (item,) = _parse(_page(_job("j3", apply_options=[])))
        assert item.url.startswith("https://www.google.com/search")

    def test_remote_location_sets_flag(self) -> None:
        (item,) = _parse(_page(_job("j4", location="Remote - Brazil")))
        assert item.remote is True

    def test_missing_ids_and_links_degrade_gracefully(self) -> None:
        items = _parse(
            _page(
                _job("", apply_options=[], share_link="", link=""),
                _job("j5", title=""),
                "not-a-dict",
                _job("j6"),
            )
        )
        assert [i.external_id for i in items] == ["google:j6"]

    def test_rejects_malformed_payloads(self) -> None:
        with pytest.raises(ValueError, match="not an object"):
            _parse("nope")
        with pytest.raises(ValueError, match="jobs_results"):
            _parse({"jobs_results": "nope"})


class TestGoogleJobsEnrichment:
    def test_job_highlights_appended_to_description(self) -> None:
        job = _job(
            "j7",
            job_highlights=[
                {"title": "Qualifications", "items": ["Python", "FastAPI"]},
                {"title": "Benefits", "items": ["Health insurance"]},
            ],
        )
        (item,) = _parse(_page(job))
        assert "Qualifications:" in item.description
        assert "- Python" in item.description
        assert "- FastAPI" in item.description
        assert item.description.startswith("Build APIs")

    def test_detected_extensions_drive_posted_at_salary_remote(self) -> None:
        job = _job(
            "j8",
            detected_extensions={
                "posted_at": "4 days ago",
                "salary": "R$ 5.000 - R$ 8.000",
                "work_from_home": True,
            },
        )
        (item,) = _parse(_page(job))
        assert item.posted_at == datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)
        assert item.salary_min == 5000
        assert item.salary_max == 8000
        assert item.currency == "BRL"
        assert item.salary_period is None
        assert item.remote is True

    def test_relative_posted_at_unparseable_stays_none(self) -> None:
        job = _job("j9", detected_extensions={"posted_at": "recently"})
        (item,) = _parse(_page(job))
        assert item.posted_at is None

    def test_extensions_become_tags(self) -> None:
        job = _job("j10", extensions=["Full-time", "Remote", "Health insurance"])
        (item,) = _parse(_page(job))
        assert item.tags == ("full-time", "health-insurance", "remote")

    def test_usd_salary_parsing(self) -> None:
        job = _job("j11", detected_extensions={"salary": "$50K-$70K"})
        (item,) = _parse(_page(job))
        assert item.salary_min == 50000
        assert item.salary_max == 70000
        assert item.currency == "USD"

    def test_unmarked_currency_still_parses_amounts(self) -> None:
        job = _job("j12", detected_extensions={"salary": "60K-80K per year"})
        (item,) = _parse(_page(job))
        assert item.salary_min == 60000
        assert item.salary_max == 80000
        assert item.currency is None
        assert item.salary_period == SalaryPeriod.ANNUAL


class TestGoogleJobsNextToken:
    def test_returns_token_when_present(self) -> None:
        payload = {"serpapi_pagination": {"next_page_token": "tok-1"}}
        assert google_jobs_next_token(payload) == "tok-1"

    def test_returns_none_when_absent_or_malformed(self) -> None:
        assert google_jobs_next_token({}) is None
        assert google_jobs_next_token({"serpapi_pagination": {}}) is None
        assert google_jobs_next_token({"serpapi_pagination": "nope"}) is None
        assert google_jobs_next_token("nope") is None
