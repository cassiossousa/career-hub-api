"""Greenhouse/Lever board payload parsers (no network)."""

from __future__ import annotations

import pytest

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

    def test_rejects_non_object_payload(self) -> None:
        with pytest.raises(ValueError, match="not an object"):
            parse_greenhouse_board([], board="acme")

    def test_rejects_missing_jobs_key(self) -> None:
        with pytest.raises(ValueError, match="missing 'jobs' list"):
            parse_greenhouse_board({}, board="acme")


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
