"""Shared builders for portfolio domain tests."""

from __future__ import annotations

from job_tracker_api.domain import portfolio as port_domain


def _base_basics() -> port_domain.PortfolioBasics:
    return port_domain.PortfolioBasics(
        full_name="Ada Lovelace",
        headline="Backend Engineer",
        subtitle="Open to work",
        location="Salvador, BR",
    )


def _experience_dict(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "company": "Acme",
        "role": "Dev",
        "location": None,
        "start": "2021-03",
        "end": None,
        "bullets": [],
    }
    base.update(overrides)
    return base
