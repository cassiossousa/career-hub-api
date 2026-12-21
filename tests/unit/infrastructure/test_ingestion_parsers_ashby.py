"""Ashby job-board payload parser tests (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.infrastructure.ingestion_parsers_ashby import parse_ashby_board

from .board_payloads import ASHBY_PAYLOAD


def _posting(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "job-1",
        "title": "Engineer",
        "jobUrl": "https://jobs.ashbyhq.com/acme/job-1",
        "location": "Berlin",
        "descriptionPlain": "Body text",
    }
    base.update(overrides)
    return base


class TestParseAshbyBoard:
    def test_parses_postings_and_skips_incomplete(self) -> None:
        items = parse_ashby_board(ASHBY_PAYLOAD, org="acme-corp")
        assert len(items) == 1
        item = items[0]
        assert item.external_id == "acme-corp:8fb1615c-34bf-47c4-a1d1-b7b2f836bbd3"
        assert item.company == "Acme Corp"
        assert item.remote is True
        assert item.description == "Build APIs"
        assert item.contract_type == "FullTime"
        assert item.tags == ("engineering", "platform")
        assert item.posted_at is not None
        assert item.emphasized == ("APIs",)

    def test_rejects_non_dict_payload(self) -> None:
        with pytest.raises(ValueError, match=r"^ashby payload is not an object$"):
            parse_ashby_board([], org="acme")

    def test_rejects_payload_missing_jobs(self) -> None:
        with pytest.raises(ValueError, match=r"^ashby payload missing 'jobs' list$"):
            parse_ashby_board({"not": "jobs"}, org="acme")

    def test_hybrid_is_remote_flag_only_via_location(self) -> None:
        # Ashby sets isRemote=true even on hybrid roles; workplaceType wins.
        hybrid = _posting(workplaceType="Hybrid", isRemote=True)
        (item,) = parse_ashby_board({"jobs": [hybrid]}, org="acme")
        assert item.remote is False
        remote_text = _posting(workplaceType="Hybrid", isRemote=True, location="Remote - US")
        (item,) = parse_ashby_board({"jobs": [remote_text]}, org="acme")
        assert item.remote is True

    def test_bare_is_remote_counts_when_no_workplace_type(self) -> None:
        posting = _posting(isRemote=True)
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.remote is True

    def test_onsite_with_remote_word_in_title_stays_remote_flag(self) -> None:
        posting = _posting(workplaceType="OnSite", title="Remote-friendly Engineer")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.remote is True

    def test_description_html_fallback_and_emphasis(self) -> None:
        posting = _posting(descriptionPlain="", descriptionHtml="<p>Need <b>Python</b></p>")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert "Python" in item.description
        assert item.emphasized == ("Python",)

    def test_bad_timestamp_degrades_to_none(self) -> None:
        posting = _posting(publishedAt="not-a-date")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.posted_at is None

    def test_skips_non_dict_jobs_and_missing_url(self) -> None:
        payload = {"jobs": ["junk", _posting(jobUrl=""), _posting(id="ok", title="Dev")]}
        (item,) = parse_ashby_board(payload, org="acme")
        assert item.external_id == "acme:ok"

    def test_skips_non_string_job_id(self) -> None:
        assert parse_ashby_board({"jobs": [_posting(id=123)]}, org="acme") == ()

    def test_workplace_remote_type_marks_remote(self) -> None:
        posting = _posting(workplaceType="Remote", location="Berlin", title="Engineer")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.remote is True

    def test_remote_flag_from_location_without_isremote(self) -> None:
        posting = _posting(location="Remote - US")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.remote is True

    def test_remote_flag_from_title_without_isremote(self) -> None:
        posting = _posting(title="Remote Engineer", location="Berlin")
        (item,) = parse_ashby_board({"jobs": [posting]}, org="acme")
        assert item.remote is True

    def test_location_and_remote_fallbacks(self) -> None:
        onsite = _posting(location="Berlin", title="Engineer")
        (item,) = parse_ashby_board({"jobs": [onsite]}, org="acme")
        assert item.location == "Berlin"
        untitled_remote = _posting(location="", title="Remote Engineer")
        (item,) = parse_ashby_board({"jobs": [untitled_remote]}, org="acme")
        assert item.location == "Remote"
