"""Unit tests for salary benchmark domain statistics and normalization."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime

import pytest

from job_tracker_api.domain.job_types import JobArea, JobLevel, JobSource, SalaryPeriod
from job_tracker_api.domain.jobs import Job
from job_tracker_api.domain.salary_benchmark import (
    _percentile,
    benchmark_stats,
    classify_salary_confidence,
    compute_salary_percentiles,
    from_annual,
    location_bucket,
    normalize_midpoint,
    pick_peer_group,
    to_annual,
)
from tests.support.fakes.builders import job

NOW = datetime(2025, 6, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class _PeerSpec:
    """Peer-job overrides; defaults mirror a junior BRL backend posting."""

    currency: str = "BRL"
    period: SalaryPeriod = SalaryPeriod.MONTHLY
    area: JobArea = JobArea.BACKEND
    level: JobLevel = JobLevel.JUNIOR
    remote: bool = False
    location: str = "Salvador, BA"
    source: JobSource = JobSource.MANUAL


def _peer(job_id: int, low: int, high: int, spec: _PeerSpec = _PeerSpec()) -> Job:
    return replace(
        job(job_id),
        salary_min=low,
        salary_max=high,
        currency=spec.currency,
        salary_period=spec.period,
        area=spec.area,
        level=spec.level,
        remote=spec.remote,
        location=spec.location,
        source=spec.source,
        posted_at=NOW,
    )


class TestConfidence:
    def test_tiers(self) -> None:
        assert classify_salary_confidence(10) == "high"
        assert classify_salary_confidence(9) == "medium"
        assert classify_salary_confidence(4) == "medium"
        assert classify_salary_confidence(3) == "low"
        assert classify_salary_confidence(1) == "low"
        assert classify_salary_confidence(0) == "none"


class TestPercentiles:
    def test_single_value(self) -> None:
        assert compute_salary_percentiles([100]) == (100, 100, 100, 100, 100, 100.0)

    def test_even_sample_interpolates(self) -> None:
        p25, p50, p75, lo, hi, mean = compute_salary_percentiles([10, 20, 30, 40])
        assert (p25, p50, p75, lo, hi) == (18, 25, 32, 10, 40)
        assert mean == 25.0

    def test_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="at least one"):
            compute_salary_percentiles([])

    def test_two_values_interpolate(self) -> None:
        # Guards the single-value fast path: two samples must interpolate.
        assert compute_salary_percentiles([10, 20])[1] == 15

    def test_percentile_message_and_top_edge(self) -> None:
        with pytest.raises(ValueError, match=r"^percentile requires at least one value$"):
            _percentile([], 0.5)
        assert _percentile([10, 20], 1.0) == 20


class TestBenchmarkStats:
    def test_mixed_periods_normalize(self) -> None:
        peers = [
            _peer(2, 1000, 3000),  # monthly BRL mid 2000 -> 24000 annual
            _peer(3, 20000, 28000, _PeerSpec(period=SalaryPeriod.ANNUAL)),  # annual mid 24000
        ]
        stats = benchmark_stats(
            peers,
            currency="BRL",
            period=SalaryPeriod.ANNUAL,
        )
        assert stats is not None
        assert stats.sample_size == 2
        assert stats.p50_mid == 24000
        assert stats.currency == "BRL"
        assert stats.period is SalaryPeriod.ANNUAL

    def test_unconvertible_returns_none(self) -> None:
        peers = [_peer(2, 1000, 3000, _PeerSpec(currency="USD"))]
        assert (
            benchmark_stats(peers, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates={}) is None
        )

    def test_source_breakdown_counts_convertible_only(self) -> None:
        peers = [
            _peer(2, 1000, 3000, _PeerSpec(source=JobSource.GREENHOUSE)),
            _peer(3, 2000, 4000, _PeerSpec(source=JobSource.GREENHOUSE)),
            _peer(
                4,
                5000,
                7000,
                _PeerSpec(source=JobSource.LEVER, period=SalaryPeriod.UNKNOWN),
            ),
        ]
        stats = benchmark_stats(
            peers,
            currency="BRL",
            period=SalaryPeriod.MONTHLY,
        )
        assert stats is not None
        assert stats.sample_size == 2
        assert [(s.source, s.count) for s in stats.sources] == [(JobSource.GREENHOUSE, 2)]

    def test_posted_window_and_mean_rounding(self) -> None:
        peers = [
            _peer(2, 100, 100),
            _peer(3, 100, 100),
            _peer(4, 100, 102),
        ]
        stats = benchmark_stats(peers, currency="BRL", period=SalaryPeriod.MONTHLY)
        assert stats is not None
        assert stats.newest_posted_at == NOW
        assert stats.oldest_posted_at == NOW
        assert stats.mean_mid == 100.33

    def test_posted_window_ignores_missing_dates(self) -> None:
        older = datetime(2025, 1, 1, tzinfo=UTC)
        peers = [
            _peer(2, 1000, 3000),
            replace(_peer(3, 2000, 4000), posted_at=older),
            replace(_peer(4, 1500, 3500), posted_at=None),
        ]
        stats = benchmark_stats(peers, currency="BRL", period=SalaryPeriod.MONTHLY)
        assert stats is not None
        assert stats.newest_posted_at == NOW
        assert stats.oldest_posted_at == older

    def test_source_breakdown_orders_by_count_then_name(self) -> None:
        peers = [
            _peer(2, 1000, 3000, _PeerSpec(source=JobSource.GREENHOUSE)),
            _peer(3, 2000, 4000, _PeerSpec(source=JobSource.LEVER)),
            _peer(4, 3000, 5000, _PeerSpec(source=JobSource.LEVER)),
            _peer(5, 4000, 6000, _PeerSpec(source=JobSource.MANUAL)),
        ]
        stats = benchmark_stats(peers, currency="BRL", period=SalaryPeriod.MONTHLY)
        assert stats is not None
        assert [(s.source, s.count) for s in stats.sources] == [
            (JobSource.LEVER, 2),
            (JobSource.GREENHOUSE, 1),
            (JobSource.MANUAL, 1),
        ]


class TestPeerSelection:
    def test_prefers_same_area_remote_location(self) -> None:
        target = _peer(1, 1000, 2000)
        exact = _peer(2, 1000, 2000)
        other_area = _peer(3, 1000, 2000, _PeerSpec(area=JobArea.FRONTEND))
        group, scope = pick_peer_group(target, [other_area, exact])
        assert scope == "role-market"
        assert [g.id for g in group] == [exact.id]

    def test_excludes_target_itself(self) -> None:
        target = _peer(1, 1000, 2000)
        group, scope = pick_peer_group(target, [target])
        assert group == []
        assert scope == "none"

    def test_widens_to_market_when_no_match(self) -> None:
        target = _peer(1, 1000, 2000)
        far = _peer(9, 9000, 11000, _PeerSpec(area=JobArea.DATA, location="Berlin, Germany"))
        group, scope = pick_peer_group(target, [far])
        assert scope == "market"
        assert len(group) == 1

    def test_area_location_scope_when_remote_differs(self) -> None:
        target = _peer(1, 1000, 2000)
        candidate = _peer(2, 1000, 2000, _PeerSpec(remote=True))
        group, scope = pick_peer_group(target, [candidate])
        assert scope == "area-location"
        assert [g.id for g in group] == [candidate.id]

    def test_area_scope_when_location_differs(self) -> None:
        target = _peer(1, 1000, 2000)
        candidate = _peer(2, 1000, 2000, _PeerSpec(remote=True, location="Berlin, Germany"))
        group, scope = pick_peer_group(target, [candidate])
        assert scope == "area"
        assert [g.id for g in group] == [candidate.id]


class TestLocationBucket:
    def test_buckets(self) -> None:
        assert location_bucket("Salvador, BA") == "br"
        assert location_bucket("São Paulo, Brazil") == "br"
        assert location_bucket("New York, NY, USA") == "us"
        assert location_bucket("Berlin, Germany") == "other"


class TestNormalizeMidpoint:
    def test_same_currency_period_passthrough(self) -> None:
        peer = _peer(9, 1000, 3000)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            == 2000
        )

    def test_cross_period_monthly_to_annual(self) -> None:
        peer = _peer(9, 1000, 3000)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.ANNUAL, fx_rates=None)
            == 24000
        )

    def test_cross_currency_uses_fx(self) -> None:
        peer = _peer(9, 1000, 3000, _PeerSpec(currency="USD", period=SalaryPeriod.ANNUAL))
        assert (
            normalize_midpoint(
                peer,
                currency="BRL",
                period=SalaryPeriod.ANNUAL,
                fx_rates={"USD": 5.0},
            )
            == 10000
        )

    def test_missing_fx_excludes(self) -> None:
        peer = _peer(9, 1000, 3000, _PeerSpec(currency="USD"))
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates={})
            is None
        )

    def test_unknown_period_excludes(self) -> None:
        peer = _peer(9, 1000, 3000, _PeerSpec(period=SalaryPeriod.UNKNOWN))
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            is None
        )

    def test_unknown_target_period_excludes(self) -> None:
        peer = _peer(9, 1000, 3000)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.UNKNOWN, fx_rates=None)
            is None
        )

    def test_missing_salary_excludes(self) -> None:
        peer = replace(_peer(9, 1000, 3000), salary_min=None)
        assert (
            normalize_midpoint(peer, currency="BRL", period=SalaryPeriod.MONTHLY, fx_rates=None)
            is None
        )


class TestPeriodConversion:
    def test_annualize_and_back(self) -> None:
        assert to_annual(1000, SalaryPeriod.MONTHLY) == 12000
        assert to_annual(50, SalaryPeriod.HOURLY) == 104000
        assert to_annual(5000, SalaryPeriod.ANNUAL) == 5000
        assert to_annual(5000, SalaryPeriod.UNKNOWN) is None
        assert from_annual(12000, SalaryPeriod.MONTHLY) == 1000
        assert from_annual(12000, SalaryPeriod.UNKNOWN) is None
