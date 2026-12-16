"""Lever ATS adapter: ``inspect`` plugin entry point + apply-page URL."""

from __future__ import annotations

from job_tracker_api.infrastructure.ats.lever.inspect import apply_page_url, inspect

__all__ = ["apply_page_url", "inspect"]
