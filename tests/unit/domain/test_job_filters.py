"""Tests for deterministic filter-result evaluation."""

from __future__ import annotations

from job_tracker_api.domain.job_filters import FilterSubject, evaluate_filter_result
from job_tracker_api.domain.job_types import (
    JobArea,
    JobFilterResult,
    JobLevel,
)
from job_tracker_api.domain.portfolio_filters import PortfolioFilters


def _filters(
    *,
    levels: tuple[JobLevel, ...] = (),
    areas: tuple[JobArea, ...] = (),
    locations: tuple[str, ...] = (),
    remote_only: bool = False,
) -> PortfolioFilters:
    return PortfolioFilters(
        levels=levels, areas=areas, locations=locations, remote_only=remote_only
    )


def test_no_constraints_passes() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.SENIOR, area=JobArea.BACKEND, location="Berlin", remote=False
        ),
        filters=_filters(),
    )
    assert result is JobFilterResult.PASSED


def test_level_filtered() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.SENIOR, area=JobArea.BACKEND, location="Berlin", remote=True
        ),
        filters=_filters(levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_LEVEL


def test_unknown_level_filtered_when_whitelist_excludes_it() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.UNKNOWN, area=JobArea.BACKEND, location="Berlin", remote=True
        ),
        filters=_filters(levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_LEVEL


def test_unknown_level_passes_when_explicitly_whitelisted() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.UNKNOWN, area=JobArea.BACKEND, location="Berlin", remote=True
        ),
        filters=_filters(levels=(JobLevel.JUNIOR, JobLevel.UNKNOWN)),
    )
    assert result is JobFilterResult.PASSED


def test_unknown_level_passes_without_level_constraint() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.UNKNOWN, area=JobArea.BACKEND, location="Berlin", remote=True
        ),
        filters=_filters(),
    )
    assert result is JobFilterResult.PASSED


def test_area_filtered() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.JUNIOR, area=JobArea.MOBILE, location="Berlin", remote=True
        ),
        filters=_filters(areas=(JobArea.BACKEND,), levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_AREA


def test_location_filtered_case_insensitive() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.JUNIOR, area=JobArea.BACKEND, location="Sao Paulo, BR", remote=True
        ),
        filters=_filters(locations=("berlin",)),
    )
    assert result is JobFilterResult.FILTERED_LOCATION


def test_location_substring_match() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.JUNIOR, area=JobArea.BACKEND, location="Remote - Germany", remote=True
        ),
        filters=_filters(locations=("germany",)),
    )
    assert result is JobFilterResult.PASSED


def test_remote_only_filters_onsite() -> None:
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.JUNIOR, area=JobArea.BACKEND, location="Berlin", remote=False
        ),
        filters=_filters(remote_only=True),
    )
    assert result is JobFilterResult.FILTERED_REMOTE


def test_first_failing_rule_wins() -> None:
    """Level beats area beats location beats remote."""
    result = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.SENIOR, area=JobArea.MOBILE, location="Nowhere", remote=False
        ),
        filters=_filters(
            levels=(JobLevel.JUNIOR,),
            areas=(JobArea.BACKEND,),
            locations=("berlin",),
            remote_only=True,
        ),
    )
    assert result is JobFilterResult.FILTERED_LEVEL


def test_evaluation_is_deterministic() -> None:
    filters = _filters(levels=(JobLevel.JUNIOR, JobLevel.MID))
    first = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.MID, area=JobArea.FULLSTACK, location="Lisbon", remote=True
        ),
        filters=filters,
    )
    second = evaluate_filter_result(
        subject=FilterSubject(
            level=JobLevel.MID, area=JobArea.FULLSTACK, location="Lisbon", remote=True
        ),
        filters=filters,
    )
    assert first is second is JobFilterResult.PASSED
