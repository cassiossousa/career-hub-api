"""Deterministic filter evaluation for ingested jobs.

Answers "why was this job cut?" for the Radar ingestion pipeline: given a
job's categorical fields and the portfolio's stored ``PortfolioFilters``,
return the first ``JobFilterResult`` that explains the outcome. Pure,
stdlib-only, no clock — identical inputs always produce the same result.
See ``.agents/context/0024-ingestion-pipeline.md``.
"""

from __future__ import annotations

from dataclasses import dataclass

from job_tracker_api.domain.job_types import JobArea, JobFilterResult, JobLevel
from job_tracker_api.domain.portfolio_filters import PortfolioFilters


@dataclass(frozen=True, slots=True)
class FilterSubject:
    """Categorical job attributes a filter rule evaluates."""

    level: JobLevel
    area: JobArea
    location: str
    remote: bool


def evaluate_filter_result(
    *,
    subject: FilterSubject,
    filters: PortfolioFilters,
) -> JobFilterResult:
    """Evaluate a job against portfolio filters; first failing rule wins.

    Evaluation order matches ``PortfolioFilters`` field order:
    levels → areas → locations → remote_only. Empty whitelists mean "no
    constraint". ``JobLevel.UNKNOWN`` fails closed: when a level
    whitelist is set, undetermined seniority is filtered like any other
    non-matching level unless ``unknown`` is explicitly whitelisted.
    """
    for failed, result in _failure_rules(subject, filters):
        if failed:
            return result
    return JobFilterResult.PASSED


def _failure_rules(
    subject: FilterSubject, filters: PortfolioFilters
) -> tuple[tuple[bool, JobFilterResult], ...]:
    return (
        (
            bool(filters.levels) and subject.level not in filters.levels,
            JobFilterResult.FILTERED_LEVEL,
        ),
        (
            bool(filters.areas) and subject.area not in filters.areas,
            JobFilterResult.FILTERED_AREA,
        ),
        (
            bool(filters.locations) and not _location_matches(subject.location, filters.locations),
            JobFilterResult.FILTERED_LOCATION,
        ),
        (filters.remote_only and not subject.remote, JobFilterResult.FILTERED_REMOTE),
    )


def _location_matches(location: str, needles: tuple[str, ...]) -> bool:
    """Case-insensitive substring match, mirroring the repository's ilike."""
    haystack = location.casefold()
    return any(needle.casefold() in haystack for needle in needles)
