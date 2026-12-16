"""Hypothesis property tests for filter-result precedence (split from test_job_filters)."""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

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


_LEVELS = st.lists(st.sampled_from(list(JobLevel)), unique=True, max_size=4)
_AREAS = st.lists(st.sampled_from(list(JobArea)), unique=True, max_size=4)
_LOCATIONS = st.lists(
    st.text(alphabet=st.characters(whitelist_categories=("L", "N", "P")), max_size=30)
    .filter(lambda s: s.strip())
    .map(lambda s: s.strip()),
    unique=True,
    max_size=5,
)
_JOB = st.tuples(
    st.sampled_from(list(JobLevel)),
    st.sampled_from(list(JobArea)),
    st.text(max_size=60),
    st.booleans(),
)
_FILTERS = st.builds(
    _filters,
    levels=_LEVELS.map(tuple),
    areas=_AREAS.map(tuple),
    locations=_LOCATIONS.map(tuple),
    remote_only=st.booleans(),
)


_JobInputs = tuple[JobLevel, JobArea, str, bool]


def _passes_earlier_rules(
    result: JobFilterResult, job: _JobInputs, filters: PortfolioFilters
) -> bool:
    """Whether every rule before ``result``'s rule would have passed."""
    level, area, location, remote = job
    order = [
        JobFilterResult.FILTERED_LEVEL,
        JobFilterResult.FILTERED_AREA,
        JobFilterResult.FILTERED_LOCATION,
        JobFilterResult.FILTERED_REMOTE,
    ]
    if result not in order:
        return True
    cutoff = order.index(result)
    checks = [
        not filters.levels or level in filters.levels,
        not filters.areas or area in filters.areas,
        not filters.locations
        or any(n.casefold() in location.casefold() for n in filters.locations),
        remote or not filters.remote_only,
    ]
    return all(checks[:cutoff])


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(job=_JOB, filters=_FILTERS)
def test_filter_result_precedence_chain(job: _JobInputs, filters: PortfolioFilters) -> None:
    level, area, location, remote = job
    result = evaluate_filter_result(
        subject=FilterSubject(level=level, area=area, location=location, remote=remote),
        filters=filters,
    )
    assert isinstance(result, JobFilterResult)
    assert _passes_earlier_rules(
        result, job, filters
    ), f"{result} returned although an earlier rule failed: {job} vs {filters}"


@settings(max_examples=50, deadline=None)
@given(job=_JOB)
def test_empty_filters_always_pass(job: _JobInputs) -> None:
    level, area, location, remote = job
    result = evaluate_filter_result(
        subject=FilterSubject(level=level, area=area, location=location, remote=remote),
        filters=_filters(),
    )
    assert result is JobFilterResult.PASSED


@settings(max_examples=50, deadline=None)
@given(job=_JOB)
def test_remote_only_is_the_last_gate(job: _JobInputs) -> None:
    level, area, location, remote = job
    filters = _filters(remote_only=True)
    result = evaluate_filter_result(
        subject=FilterSubject(level=level, area=area, location=location, remote=remote),
        filters=filters,
    )
    assert result is (JobFilterResult.PASSED if remote else JobFilterResult.FILTERED_REMOTE)
