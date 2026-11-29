"""Parser tests for SerpApi google_jobs responses (pure, no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.infrastructure.ingestion_parsers_google import (
    google_jobs_next_token,
    parse_google_jobs,
)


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


class TestParseGoogleJobs:
    def test_maps_posting_fields(self) -> None:
        (item,) = parse_google_jobs(_page(_job("j1")))
        assert item.url == "https://acme.com/jobs/1"
        assert item.title == "Backend Engineer"
        assert item.company == "Acme"
        assert item.location == "São Paulo, SP"
        assert item.external_id == "google:j1"
        assert item.remote is False

    def test_accepts_jobs_envelope(self) -> None:
        payload = {"jobs_results": {"jobs": [_job("j2")]}}
        (item,) = parse_google_jobs(payload)
        assert item.external_id == "google:j2"

    def test_falls_back_to_share_link_without_apply_options(self) -> None:
        (item,) = parse_google_jobs(_page(_job("j3", apply_options=[])))
        assert item.url.startswith("https://www.google.com/search")

    def test_remote_location_sets_flag(self) -> None:
        (item,) = parse_google_jobs(_page(_job("j4", location="Remote - Brazil")))
        assert item.remote is True

    def test_missing_ids_and_links_degrade_gracefully(self) -> None:
        items = parse_google_jobs(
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
            parse_google_jobs("nope")
        with pytest.raises(ValueError, match="jobs_results"):
            parse_google_jobs({"jobs_results": "nope"})


class TestGoogleJobsNextToken:
    def test_returns_token_when_present(self) -> None:
        payload = {"serpapi_pagination": {"next_page_token": "tok-1"}}
        assert google_jobs_next_token(payload) == "tok-1"

    def test_returns_none_when_absent_or_malformed(self) -> None:
        assert google_jobs_next_token({}) is None
        assert google_jobs_next_token({"serpapi_pagination": {}}) is None
        assert google_jobs_next_token({"serpapi_pagination": "nope"}) is None
        assert google_jobs_next_token("nope") is None
