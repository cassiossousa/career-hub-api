"""Parser tests: deterministic payload -> IngestedJob conversion (no network)."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.domain.ingestion import IngestedJob
from job_tracker_api.infrastructure.ingestion_parsers import (
    html_to_text,
    parse_remoteok,
    parse_rfc822_date,
    parse_weworkremotely,
)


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
    assert job.posted_at is not None
    assert job.posted_at.year == 2025
    assert "Build" in job.description
    assert "APIs" in job.description
    assert "<" not in job.description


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


def _wwr_item(title: str, link: str, pub: str = "Mon, 01 Jan 2024 00:00:00 GMT") -> str:
    return (
        "<item>"
        f"<title>{title}</title>"
        f"<link>{link}</link>"
        f"<pubDate>{pub}</pubDate>"
        "<description><![CDATA[<p>Hello <b>world</b></p>]]></description>"
        "<region>Europe</region>"
        "</item>"
    )


def test_parse_weworkremotely_extracts_company_and_role() -> None:
    xml = (
        '<?xml version="1.0"?><rss version="2.0" '
        'xmlns:content="http://purl.org/rss/1.0/modules/content/" '
        'xmlns:region="http://weworkremotely.com/">'
        "<channel>"
        + _wwr_item("Acme Corp: Senior Python Dev", "https://weworkremotely.com/remote-jobs/1")
        + _wwr_item("Solo Role No Company", "https://weworkremotely.com/remote-jobs/2")
        + "</channel></rss>"
    )
    jobs = parse_weworkremotely(xml)
    # The "Solo Role No Company" item lacks the "Company: Role" convention
    # and is skipped — IngestedJob.company is required.
    assert len(jobs) == 1
    first = jobs[0]
    assert first.company == "Acme Corp"
    assert first.title == "Senior Python Dev"
    assert first.location == "Europe"
    assert first.remote is True
    assert first.posted_at is not None
    assert first.posted_at.year == 2024
    assert first.external_id is not None
    assert first.external_id.startswith("wwr-")
    assert "Hello" in first.description
    assert "world" in first.description
    assert "<" not in first.description


def test_parse_weworkremotely_rejects_invalid_xml() -> None:
    with pytest.raises(ValueError, match="invalid RSS XML"):
        parse_weworkremotely("<rss><channel><item>")


def test_parse_weworkremotely_skips_items_missing_fields() -> None:
    xml = "<rss><channel><item><title>T</title></item></channel></rss>"
    assert parse_weworkremotely(xml) == ()


def test_parse_rfc822_date_handles_gmt_and_invalid() -> None:
    parsed = parse_rfc822_date("Mon, 01 Jan 2024 00:00:00 GMT")
    assert parsed is not None
    assert parsed.year == 2024
    assert parse_rfc822_date("not a date") is None
    assert parse_rfc822_date("") is None


def test_html_to_text_strips_scripts_and_scripts_tags() -> None:
    html = "<div>Hi<script>evil()</script><style>x{}</style><p>There</p></div>"
    text = html_to_text(html)
    assert "Hi" in text
    assert "There" in text
    assert "evil" not in text
    assert "x{}" not in text


def test_html_to_text_collapses_blank_lines() -> None:
    assert html_to_text("<p>a</p>\n\n\n<p>b</p>") == "a\nb"


def test_parsers_return_ingested_job_type() -> None:
    jobs = parse_remoteok(
        [{"id": "1", "position": "P", "company": "C", "location": "L", "url": "https://x.co/1"}]
    )
    assert all(isinstance(j, IngestedJob) for j in jobs)
