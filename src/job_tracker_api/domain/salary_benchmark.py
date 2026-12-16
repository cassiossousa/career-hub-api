"""Salary benchmark domain: percentile stats over disclosed job salaries.

Pure and deterministic — the service fetches candidate ``Job`` rows and this
module decides peer scope, unit normalization, statistics, and confidence.
Period annualization and FX conversion live in ``salary_norm``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource, SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.validation import JobId

__all__ = [
    "SalaryBenchmark",
    "SalaryBenchmarkStats",
    "SalaryConfidenceTier",
    "SalarySampleSource",
    "benchmark_stats",
    "classify_salary_confidence",
    "compute_salary_percentiles",
    "location_bucket",
    "pick_peer_group",
    "salary_midpoint",
]

SalaryConfidenceTier = Literal["high", "medium", "low", "none"]

# Annualization factors: hourly assumes 40h/week x 52 weeks = 2080h/year.
_PERIOD_TO_ANNUAL: dict[SalaryPeriod, int | None] = {
    SalaryPeriod.ANNUAL: 1,
    SalaryPeriod.MONTHLY: 12,
    SalaryPeriod.HOURLY: 2080,
    SalaryPeriod.UNKNOWN: None,
}


def to_annual(value: int, period: SalaryPeriod) -> int | None:
    """Convert a salary figure to its annual equivalent; ``None`` if unknown."""
    factor = _PERIOD_TO_ANNUAL.get(period)
    return None if factor is None else value * factor


def from_annual(value: int, period: SalaryPeriod) -> int | None:
    """Convert an annual figure to ``period``; ``None`` when not convertible."""
    factor = _PERIOD_TO_ANNUAL.get(period)
    if factor is None or factor == 0:
        return None
    return round(value / factor)


_CONFIDENCE_HIGH = 10
_CONFIDENCE_MEDIUM = 4

_BR_LOCATION_HINTS = ("brasil", "brazil", "br,", "salvador", "paulo", "rio ", "curitiba", "recife")
_US_LOCATION_HINTS = ("united states", "usa", "u.s.", "us-", "-us", "america")


@dataclass(frozen=True, slots=True)
class SalarySampleSource:
    """Per-source contribution to the benchmark sample."""

    source: JobSource
    count: int


@dataclass(frozen=True, slots=True)
class SalaryBenchmarkStats:
    """Percentile statistics over peer midpoints in one currency/period."""

    sample_size: int
    currency: str
    period: SalaryPeriod
    p25_min: int
    p50_mid: int
    p75_max: int
    observed_min: int
    observed_max: int
    mean_mid: float
    sources: tuple[SalarySampleSource, ...]
    newest_posted_at: datetime | None
    oldest_posted_at: datetime | None


@dataclass(frozen=True, slots=True)
class SalaryBenchmark:
    """Runtime-computed salary expectation benchmark for one job."""

    job_id: JobId | None
    job_title: str
    job_company: str
    job_area: JobArea
    job_level: JobLevel
    job_location: str
    job_remote: bool
    job_currency: str | None
    job_salary_min: int | None
    job_salary_max: int | None
    job_salary_period: SalaryPeriod
    suggested_min: int | None
    suggested_max: int | None
    suggested_mid: int | None
    suggested_currency: str
    suggested_period: SalaryPeriod
    confidence_tier: SalaryConfidenceTier
    rationale: str
    stats: SalaryBenchmarkStats | None
    generated_at: datetime


def classify_salary_confidence(sample_size: int) -> SalaryConfidenceTier:
    """Honest sample-size tier: thin samples are labelled, never hidden."""
    if sample_size >= _CONFIDENCE_HIGH:
        return "high"
    if sample_size >= _CONFIDENCE_MEDIUM:
        return "medium"
    if sample_size >= 1:
        return "low"
    return "none"


def _percentile(sorted_values: list[int], q: float) -> int:
    """Linear-interpolation percentile (numpy 'linear' method), rounded."""
    if not sorted_values:
        raise ValueError("percentile requires at least one value")
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return round(sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction)


def compute_salary_percentiles(
    midpoints: list[int],
) -> tuple[int, int, int, int, int, float]:
    """Return ``(p25, p50, p75, observed_min, observed_max, mean)``."""
    if not midpoints:
        raise ValueError("percentiles require at least one midpoint")
    ordered = sorted(midpoints)
    p25 = _percentile(ordered, 0.25)
    p50 = _percentile(ordered, 0.50)
    p75 = _percentile(ordered, 0.75)
    mean = sum(midpoints) / len(midpoints)
    return p25, p50, p75, ordered[0], ordered[-1], mean


def location_bucket(location: str) -> str:
    """Coarse geography bucket: ``br`` / ``us`` / ``other`` for peer matching."""
    folded = location.casefold()
    if any(hint in folded for hint in _BR_LOCATION_HINTS):
        return "br"
    if any(hint in folded for hint in _US_LOCATION_HINTS):
        return "us"
    return "other"


def _peer_match(target: Job, candidate: Job) -> bool:
    return (
        candidate.area == target.area
        and candidate.remote == target.remote
        and location_bucket(candidate.location) == location_bucket(target.location)
    )


def pick_peer_group(target: Job, candidates: list[Job]) -> tuple[list[Job], str]:
    """Most specific peer group with samples, widening honestly.

    Order: role-market -> area+location -> area -> whole market. Returns
    the peers and a scope label for the rationale string.
    """
    peers = [c for c in candidates if c.id != target.id]
    if not peers:
        return [], "none"
    rules: tuple[tuple[Callable[[Job], bool], str], ...] = (
        (lambda c: _peer_match(target, c), "role-market"),
        (
            lambda c: (
                c.area == target.area
                and location_bucket(c.location) == location_bucket(target.location)
            ),
            "area-location",
        ),
        (lambda c: c.area == target.area, "area"),
    )
    for predicate, scope in rules:
        group = [c for c in peers if predicate(c)]
        if group:
            return group, scope
    return peers, "market"


def salary_midpoint(job: Job) -> int | None:
    """Midpoint of a disclosed range; ``None`` when either bound is missing."""
    if job.salary_min is None or job.salary_max is None:
        return None
    return (job.salary_min + job.salary_max) // 2


def benchmark_stats(
    peers: list[Job],
    *,
    currency: str,
    period: SalaryPeriod,
    fx_rates: dict[str, float] | None = None,
) -> SalaryBenchmarkStats | None:
    """Stats over peer midpoints normalized to ``currency``/``period``.

    Each peer is annualized, re-expressed in ``period``, then converted into
    ``currency`` via ``fx_rates``. Peers that cannot be converted
    (``unknown`` period, missing FX rate) are excluded; ``None`` is returned
    when nothing convertible remains — never a fabricated sample.
    """
    midpoints: list[int] = []
    counted: list[Job] = []
    for job in peers:
        mid = normalize_midpoint(job, currency=currency, period=period, fx_rates=fx_rates)
        if mid is not None:
            midpoints.append(mid)
            counted.append(job)
    if not midpoints:
        return None
    p25, p50, p75, observed_min, observed_max, mean = compute_salary_percentiles(midpoints)
    newest, oldest = _posted_window(counted)
    return SalaryBenchmarkStats(
        sample_size=len(midpoints),
        currency=currency,
        period=period,
        p25_min=p25,
        p50_mid=p50,
        p75_max=p75,
        observed_min=observed_min,
        observed_max=observed_max,
        mean_mid=round(mean, 2),
        sources=_source_breakdown(counted),
        newest_posted_at=newest,
        oldest_posted_at=oldest,
    )


def _source_breakdown(counted: list[Job]) -> tuple[SalarySampleSource, ...]:
    """Per-source counts, largest first then by source name."""
    counts: dict[JobSource, int] = {}
    for job in counted:
        counts[job.source] = counts.get(job.source, 0) + 1
    return tuple(
        SalarySampleSource(source=source, count=counts[source])
        for source in sorted(counts, key=lambda s: (-counts[s], s.value))
    )


def _posted_window(counted: list[Job]) -> tuple[datetime | None, datetime | None]:
    """Newest/oldest ``posted_at`` among counted peers."""
    posted = [job.posted_at for job in counted if job.posted_at is not None]
    if not posted:
        return None, None
    return max(posted), min(posted)


def normalize_midpoint(
    job: Job,
    *,
    currency: str,
    period: SalaryPeriod,
    fx_rates: dict[str, float] | None,
) -> int | None:
    """Peer midpoint in target ``currency``/``period``; ``None`` if unconvertible.

    Period conversion annualizes then re-expresses; currency conversion
    multiplies by ``fx_rates[job.currency]`` (target units per source unit).
    Same-currency peers need no rate entry.
    """
    if job.salary_min is None or job.salary_max is None:
        return None
    mid = (job.salary_min + job.salary_max) // 2
    annual = to_annual(mid, job.salary_period)
    if annual is None:
        return None
    converted_period = from_annual(annual, period)
    if converted_period is None:
        return None
    return _convert_currency(converted_period, job, currency=currency, fx_rates=fx_rates)


def _convert_currency(
    value: int,
    job: Job,
    *,
    currency: str,
    fx_rates: dict[str, float] | None,
) -> int | None:
    """Re-express ``value`` (in ``job.currency``) into target ``currency``."""
    if job.currency == currency:
        return value
    rate = (fx_rates or {}).get(job.currency)
    if rate is None or rate <= 0:
        return None
    return round(value * rate)
