#!/usr/bin/env python3
"""Seed fixtures for the ephemeral fuzz target in ``scripts/fuzz_api.py``.

Some operations need TWO parent ids at once (application+contact attach)
or resources no endpoint chain can bootstrap (an apply run needs a
``saved`` application). OpenAPI links cannot express either, so the
ephemeral target gets a small fixture up front — the same remedy the
Schemathesis "missing test data" warning suggests.
"""

from __future__ import annotations

import sys
from typing import Protocol


class SeedClient(Protocol):
    """Structural type for the fuzz target's best-effort JSON client."""

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> dict[str, object] | None: ...


def _seed_application(client: SeedClient, job_id: object) -> dict[str, object] | None:
    # Applications require an existing portfolio (service-level invariant).
    client.request(
        "PUT",
        "/api/portfolio",
        {"locale": "en", "basics": {"fullName": "Fuzz Seed"}},
    )
    application = client.request("POST", "/api/applications", {"jobId": job_id, "status": "saved"})
    if application is None or "id" not in application:
        print("fuzz seed: application creation failed", file=sys.stderr)
        return None
    return application


def _seed_contact_graph(client: SeedClient, app_id: object) -> None:
    contact = client.request("POST", "/api/contacts", {"name": "Fuzz Seed Contact"})
    contact_id = contact.get("id") if isinstance(contact, dict) else None
    if contact_id is None:
        return
    client.request("POST", f"/api/applications/{app_id}/contacts/{contact_id}")
    client.request(
        "POST",
        "/api/touchpoints",
        {
            "occurredOn": "2026-01-15",
            "applicationId": app_id,
            "contactId": contact_id,
        },
    )


def seed_fuzz_target(client: SeedClient) -> None:
    """Seed linked resources so stateful fuzzing reaches nested operations."""
    job = client.request(
        "POST",
        "/api/jobs",
        {
            "source": "manual",
            "url": "https://example.com/fuzz-seed/job",
            "title": "Fuzz Seed Job",
            "company": "Fuzz Seed Co",
            "location": "Remote",
            "area": "backend",
            "level": "mid",
        },
    )
    if job is None or "id" not in job:
        print("fuzz seed: job creation failed; skipping dependent seeds", file=sys.stderr)
        return
    application = _seed_application(client, job["id"])
    if application is None:
        return
    app_id = application["id"]
    _seed_contact_graph(client, app_id)
    client.request("POST", f"/api/applications/{app_id}/apply")
    client.request(
        "PUT",
        "/api/facts/fuzz_seed_fact",
        {"category": "identity", "value": "Fuzz seed fact"},
    )
