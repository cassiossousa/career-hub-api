"""Unit tests for the apply-worker inspection budget (ADR 0034)."""

from __future__ import annotations

from datetime import date

from job_tracker_api.services.apply_politeness import ApplyInspectLimiter

_URL = "https://boards.example.com/acme/jobs/1"
_OTHER = "https://jobs.other.com/listing/9"


class TestApplyInspectLimiter:
    def test_allows_until_domain_cap_then_blocks(self) -> None:
        limiter = ApplyInspectLimiter(global_daily=0, domain_daily=2)
        assert limiter.try_acquire(_URL)
        assert limiter.try_acquire(_URL)
        assert not limiter.try_acquire(_URL)

    def test_domain_cap_is_per_host(self) -> None:
        limiter = ApplyInspectLimiter(global_daily=0, domain_daily=1)
        assert limiter.try_acquire(_URL)
        assert limiter.try_acquire(_OTHER)
        assert not limiter.try_acquire(_URL)

    def test_global_cap_spans_domains(self) -> None:
        limiter = ApplyInspectLimiter(global_daily=2, domain_daily=0)
        assert limiter.try_acquire(_URL)
        assert limiter.try_acquire(_OTHER)
        assert not limiter.try_acquire(_URL)

    def test_counts_reset_on_day_rollover(self) -> None:
        days = iter([date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 2)])
        limiter = ApplyInspectLimiter(global_daily=0, domain_daily=1, clock=lambda: next(days))
        assert limiter.try_acquire(_URL)
        assert not limiter.try_acquire(_URL)
        assert limiter.try_acquire(_URL)  # next day: counters rolled over

    def test_zero_caps_disable_limits(self) -> None:
        limiter = ApplyInspectLimiter(global_daily=0, domain_daily=0)
        for _ in range(50):
            assert limiter.try_acquire(_URL)

    def test_domain_uses_url_host(self) -> None:
        limiter = ApplyInspectLimiter(global_daily=0, domain_daily=1)
        assert limiter.try_acquire("HTTPS://Boards.Example.com:443/x")
        assert not limiter.try_acquire(_URL)
