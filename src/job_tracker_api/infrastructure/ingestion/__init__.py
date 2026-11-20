"""Ingestion infrastructure: polite HTTP, parsers, source fetchers."""

from __future__ import annotations

from job_tracker_api.infrastructure.ingestion.fetchers import build_fetchers
from job_tracker_api.infrastructure.ingestion.http import (
    FetchError,
    PoliteHttpClient,
)

__all__ = [
    "FetchError",
    "PoliteHttpClient",
    "build_fetchers",
]
