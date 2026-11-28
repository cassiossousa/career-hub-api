"""Deterministic filter evaluation for ingested jobs.

Answers "why was this job cut?" for the Radar ingestion pipeline: given a
job's categorical fields and the portfolio's stored ``PortfolioFilters``,
return the first ``JobFilterResult`` that explains the outcome. Pure,
stdlib-only, no clock — identical inputs always produce the same result.
See ``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from job_tracker_api.domain.job_types import JobArea, JobFilterResult, JobLevel
from job_tracker_api.domain.portfolio_filters import PortfolioFilters


def evaluate_filter_result(
    *,
    level: JobLevel,
    area: JobArea,
    location: str,
    remote: bool,
    filters: PortfolioFilters,
) -> JobFilterResult:
    """Evaluate a job against portfolio filters; first failing rule wins.

    Evaluation order matches ``PortfolioFilters`` field order:
    levels → areas → locations → remote_only. Empty whitelists mean "no
    constraint". ``JobLevel.UNKNOWN`` fails closed: when a level
    whitelist is set, undetermined seniority is filtered like any other
    non-matching level unless ``unknown`` is explicitly whitelisted.
    """
    if filters.levels and level not in filters.levels:
        return JobFilterResult.FILTERED_LEVEL
    if filters.areas and area not in filters.areas:
        return JobFilterResult.FILTERED_AREA
    if filters.locations and not _location_matches(location, filters.locations):
        return JobFilterResult.FILTERED_LOCATION
    if filters.remote_only and not remote:
        return JobFilterResult.FILTERED_REMOTE
    return JobFilterResult.PASSED


def _location_matches(location: str, needles: tuple[str, ...]) -> bool:
    """Case-insensitive substring match, mirroring the repository's ilike."""
    haystack = location.casefold()
    return any(needle.casefold() in haystack for needle in needles)
