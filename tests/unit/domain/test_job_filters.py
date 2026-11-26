"""Tests for deterministic filter-result evaluation."""

from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from job_tracker_api.domain.job_filters import evaluate_filter_result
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
        level=JobLevel.SENIOR,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=False,
        filters=_filters(),
    )
    assert result is JobFilterResult.PASSED


def test_level_filtered() -> None:
    result = evaluate_filter_result(
        level=JobLevel.SENIOR,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=True,
        filters=_filters(levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_LEVEL


def test_unknown_level_filtered_when_whitelist_excludes_it() -> None:
    result = evaluate_filter_result(
        level=JobLevel.UNKNOWN,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=True,
        filters=_filters(levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_LEVEL


def test_unknown_level_passes_when_explicitly_whitelisted() -> None:
    result = evaluate_filter_result(
        level=JobLevel.UNKNOWN,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=True,
        filters=_filters(levels=(JobLevel.JUNIOR, JobLevel.UNKNOWN)),
    )
    assert result is JobFilterResult.PASSED


def test_unknown_level_passes_without_level_constraint() -> None:
    result = evaluate_filter_result(
        level=JobLevel.UNKNOWN,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=True,
        filters=_filters(),
    )
    assert result is JobFilterResult.PASSED


def test_area_filtered() -> None:
    result = evaluate_filter_result(
        level=JobLevel.JUNIOR,
        area=JobArea.MOBILE,
        location="Berlin",
        remote=True,
        filters=_filters(areas=(JobArea.BACKEND,), levels=(JobLevel.JUNIOR,)),
    )
    assert result is JobFilterResult.FILTERED_AREA


def test_location_filtered_case_insensitive() -> None:
    result = evaluate_filter_result(
        level=JobLevel.JUNIOR,
        area=JobArea.BACKEND,
        location="Sao Paulo, BR",
        remote=True,
        filters=_filters(locations=("berlin",)),
    )
    assert result is JobFilterResult.FILTERED_LOCATION


def test_location_substring_match() -> None:
    result = evaluate_filter_result(
        level=JobLevel.JUNIOR,
        area=JobArea.BACKEND,
        location="Remote - Germany",
        remote=True,
        filters=_filters(locations=("germany",)),
    )
    assert result is JobFilterResult.PASSED


def test_remote_only_filters_onsite() -> None:
    result = evaluate_filter_result(
        level=JobLevel.JUNIOR,
        area=JobArea.BACKEND,
        location="Berlin",
        remote=False,
        filters=_filters(remote_only=True),
    )
    assert result is JobFilterResult.FILTERED_REMOTE


def test_first_failing_rule_wins() -> None:
    """Level beats area beats location beats remote."""
    result = evaluate_filter_result(
        level=JobLevel.SENIOR,
        area=JobArea.MOBILE,
        location="Nowhere",
        remote=False,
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
        level=JobLevel.MID,
        area=JobArea.FULLSTACK,
        location="Lisbon",
        remote=True,
        filters=filters,
    )
    second = evaluate_filter_result(
        level=JobLevel.MID,
        area=JobArea.FULLSTACK,
        location="Lisbon",
        remote=True,
        filters=filters,
    )
    assert first is second is JobFilterResult.PASSED


# --- Property tests (hypothesis): precedence + constraint invariants ---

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
        level=level, area=area, location=location, remote=remote, filters=filters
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
        level=level, area=area, location=location, remote=remote, filters=_filters()
    )
    assert result is JobFilterResult.PASSED


@settings(max_examples=50, deadline=None)
@given(job=_JOB)
def test_remote_only_is_the_last_gate(job: _JobInputs) -> None:
    level, area, location, remote = job
    filters = _filters(remote_only=True)
    result = evaluate_filter_result(
        level=level, area=area, location=location, remote=remote, filters=filters
    )
    assert result is (JobFilterResult.PASSED if remote else JobFilterResult.FILTERED_REMOTE)
