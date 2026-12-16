"""WeWorkRemotely RSS parser tests (pure, no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_weworkremotely import (
    parse_rfc822_date,
    parse_weworkremotely,
)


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
    assert first.emphasized == ("world",)
    assert "<" not in first.description


def _wwr_xml(body: str) -> str:
    return (
        '<?xml version="1.0"?><rss version="2.0" '
        'xmlns:content="http://purl.org/rss/1.0/modules/content/" '
        'xmlns:region="http://weworkremotely.com/"><channel>' + body + "</channel></rss>"
    )


def test_parse_weworkremotely_salary_tag() -> None:
    item = (
        "<item><title>Acme Corp: Backend Dev</title>"
        "<link>https://weworkremotely.com/remote-jobs/9</link>"
        "<pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>"
        "<salary>$100k - $150k</salary>"
        "<description><![CDATA[<p>Role</p>]]></description>"
        "</item>"
    )
    (job,) = parse_weworkremotely(_wwr_xml(item))
    assert job.salary_min == 100000
    assert job.salary_max == 150000
    assert job.currency == "USD"
    assert job.salary_period == SalaryPeriod.ANNUAL


def test_parse_weworkremotely_salary_falls_back_to_description() -> None:
    item = (
        "<item><title>Acme Corp: Backend Dev</title>"
        "<link>https://weworkremotely.com/remote-jobs/10</link>"
        "<pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>"
        "<description><![CDATA[<p>We offer $80,000 - $120,000 per year</p>]]></description>"
        "</item>"
    )
    (job,) = parse_weworkremotely(_wwr_xml(item))
    assert job.salary_min == 80000
    assert job.salary_max == 120000
    assert job.salary_period == SalaryPeriod.ANNUAL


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
