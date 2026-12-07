"""Greenhouse/Lever board payload parsers (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_boards import (
    parse_greenhouse_board,
    parse_lever_board,
)

GREENHOUSE_PAYLOAD = {
    "jobs": [
        {
            "id": 101,
            "title": "Backend Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
            "location": {"name": "Remote - US"},
            "content": "<p>Build <b>APIs</b> &amp; services</p>",
            "updated_at": "2025-05-01T12:00:00-04:00",
        },
        {"id": 102, "title": "", "absolute_url": "https://x", "location": {}},
    ]
}

LEVER_PAYLOAD = [
    {
        "id": "abc-123",
        "text": "Frontend Developer",
        "hostedUrl": "https://jobs.lever.co/globex/abc-123",
        "categories": {"location": "Berlin", "workplaceType": "remote"},
        "descriptionPlain": "React and TypeScript",
        "createdAt": 1746057600000,
    },
    {"id": "def-456"},
]


class TestParseGreenhouseBoard:
    def test_parses_jobs_and_skips_incomplete(self) -> None:
        items = parse_greenhouse_board(GREENHOUSE_PAYLOAD, board="acme")
        assert len(items) == 1
        item = items[0]
        assert item.external_id == "acme:101"
        assert item.company == "Acme"
        assert item.remote is True
        assert "APIs" in item.description
        assert "services" in item.description
        assert item.posted_at is not None
        assert item.posted_at.tzinfo is not None

    def test_pay_input_ranges_drive_salary_fields(self) -> None:
        payload = {
            "jobs": [
                {
                    "id": 201,
                    "title": "Platform Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/201",
                    "location": {"name": "Remote - US"},
                    "content": "<p>Infrastructure</p>",
                    "pay_input_ranges": [
                        {
                            "min_cents": 9000000,
                            "max_cents": 12000000,
                            "currency_type": "USD",
                            "title": "Base salary",
                        }
                    ],
                }
            ]
        }
        (item,) = parse_greenhouse_board(payload, board="acme")
        assert item.salary_min == 90000
        assert item.salary_max == 120000
        assert item.currency == "USD"
        assert item.salary_period == SalaryPeriod.ANNUAL

    def test_pay_range_title_sets_period(self) -> None:
        payload = {
            "jobs": [
                {
                    "id": 202,
                    "title": "Contract Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/202",
                    "location": {"name": "Remote"},
                    "content": "<p>x</p>",
                    "pay_input_ranges": [
                        {
                            "min_cents": 5000,
                            "max_cents": 7000,
                            "currency_type": "USD",
                            "title": "Hourly contract rate",
                        }
                    ],
                }
            ]
        }
        (item,) = parse_greenhouse_board(payload, board="acme")
        assert item.salary_period == SalaryPeriod.HOURLY

    def test_content_salary_text_is_fallback(self) -> None:
        payload = {
            "jobs": [
                {
                    "id": 203,
                    "title": "Analista",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/203",
                    "location": {"name": "São Paulo"},
                    "content": "<p>Salário: R$ 5.000 - R$ 8.000 por mês</p>",
                }
            ]
        }
        (item,) = parse_greenhouse_board(payload, board="acme")
        assert item.salary_min == 5000
        assert item.salary_max == 8000
        assert item.currency == "BRL"
        assert item.salary_period == SalaryPeriod.MONTHLY

    def test_rejects_non_object_payload(self) -> None:
        with pytest.raises(ValueError, match="not an object"):
            parse_greenhouse_board([], board="acme")

    def test_rejects_missing_jobs_key(self) -> None:
        with pytest.raises(ValueError, match="missing 'jobs' list"):
            parse_greenhouse_board({}, board="acme")

    def test_prefers_company_name_and_first_published(self) -> None:
        payload = {
            "jobs": [
                {
                    "id": 7,
                    "title": "Data Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/7",
                    "location": {"name": "Remote"},
                    "content": "<p>SQL</p>",
                    "company_name": "Acme Corp",
                    "first_published": "2025-04-01T09:00:00-04:00",
                    "updated_at": "2025-05-01T12:00:00-04:00",
                    "departments": [{"name": "Data Platform"}, {"name": "R&D"}],
                    "offices": [{"name": "Remote - US"}],
                }
            ]
        }
        (item,) = parse_greenhouse_board(payload, board="acme")
        assert item.company == "Acme Corp"
        assert item.posted_at is not None
        assert item.posted_at.month == 4
        assert item.tags == ("data-platform", "r-d", "remote-us")


class TestParseLeverBoard:
    def test_parses_postings_and_skips_incomplete(self) -> None:
        items = parse_lever_board(LEVER_PAYLOAD, company="globex")
        assert len(items) == 1
        item = items[0]
        assert item.external_id == "globex:abc-123"
        assert item.company == "Globex"
        assert item.remote is True
        assert item.description == "React and TypeScript"
        assert item.posted_at is not None

    def test_rejects_non_list_payload(self) -> None:
        with pytest.raises(ValueError, match="not a list"):
            parse_lever_board({}, company="globex")

    def test_merges_lists_salary_and_contract(self) -> None:
        payload = [
            {
                "id": "job-1",
                "text": "Backend Developer",
                "hostedUrl": "https://jobs.lever.co/acme/job-1",
                "categories": {
                    "location": "Remote",
                    "workplaceType": "remote",
                    "commitment": "Full-time",
                },
                "descriptionPlain": "Main body",
                "lists": [
                    {"text": "Requirements", "content": "<ul><li>Python</li></ul>"},
                    {"text": "Nice to have", "content": "<ul><li>Go</li></ul>"},
                ],
                "additionalPlain": "Equal opportunity employer",
                "salaryRange": {"min": 90000, "max": 120000, "currency": "USD"},
                "createdAt": 1746057600000,
            }
        ]
        (item,) = parse_lever_board(payload, company="acme")
        assert "Main body" in item.description
        assert "Requirements" in item.description
        assert "Python" in item.description
        assert "Nice to have" in item.description
        assert "Equal opportunity employer" in item.description
        assert item.salary_min == 90000
        assert item.salary_max == 120000
        assert item.currency == "USD"
        assert item.salary_period == SalaryPeriod.ANNUAL
        assert item.contract_type == "Full-time"

    def test_invalid_salary_currency_degrades_to_none(self) -> None:
        payload = [
            {
                "id": "job-2",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/job-2",
                "categories": {},
                "descriptionPlain": "x",
                "salaryRange": {"min": 1, "max": 2, "currency": "US Dollars"},
                "createdAt": 1746057600000,
            }
        ]
        (item,) = parse_lever_board(payload, company="acme")
        assert item.currency is None
        assert item.salary_min == 1
