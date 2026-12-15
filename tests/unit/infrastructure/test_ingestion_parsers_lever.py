"""Lever board payload parser tests (no network)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.job_types import SalaryPeriod
from job_tracker_api.infrastructure.ingestion_parsers_lever import parse_lever_board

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

    def test_bolded_list_content_becomes_emphasized(self) -> None:
        payload = [
            {
                "id": "job-9",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/job-9",
                "categories": {},
                "descriptionPlain": "Body",
                "lists": [
                    {"text": "Requirements", "content": "<p>Must have <strong>Go</strong></p>"},
                ],
                "createdAt": 1746057600000,
            }
        ]
        (item,) = parse_lever_board(payload, company="acme")
        assert item.emphasized == ("Go",)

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

    def test_degrades_bad_timestamp_and_salary_bounds(self) -> None:
        payload = [
            {
                "id": "job-3",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/job-3",
                "categories": {},
                "descriptionPlain": "x",
                "salaryRange": {"min": True, "max": "high"},
                "createdAt": "not-a-date",
            },
            {
                "id": "job-4",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/job-4",
                "categories": {},
                "descriptionPlain": "x",
                "createdAt": 10**400,
            },
        ]
        items = parse_lever_board(payload, company="acme")
        assert len(items) == 2
        assert all(item.posted_at is None for item in items)
        assert items[0].salary_min is None
        assert items[0].salary_max is None

    def test_skips_non_dict_sections_and_postings(self) -> None:
        payload = [
            "junk-entry",
            {
                "id": "job-5",
                "text": "Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/job-5",
                "categories": {},
                "descriptionPlain": "Body",
                "lists": ["junk-section", {"text": "Reqs", "content": "Go"}],
                "createdAt": 1746057600000,
            },
        ]
        (item,) = parse_lever_board(payload, company="acme")
        assert item.description == "Body\n\nReqs\nGo"
