"""Shared ATS board API payloads for ingestion parser/fetcher tests."""

from __future__ import annotations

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

ASHBY_PAYLOAD = {
    "jobs": [
        {
            "id": "8fb1615c-34bf-47c4-a1d1-b7b2f836bbd3",
            "title": "Backend Engineer",
            "jobUrl": "https://jobs.ashbyhq.com/acme-corp/8fb1615c",
            "location": "Remote - US",
            "isRemote": True,
            "workplaceType": "Remote",
            "publishedAt": "2025-05-01T12:00:00.000+00:00",
            "employmentType": "FullTime",
            "department": "Engineering",
            "team": "Platform",
            "descriptionPlain": "Build APIs",
            "descriptionHtml": "<p>Build <b>APIs</b></p>",
        },
        {"id": "no-title", "jobUrl": "https://x"},
    ]
}
