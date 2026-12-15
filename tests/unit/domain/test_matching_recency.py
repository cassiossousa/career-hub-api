"""Recency bonus: bounded, decaying, clock-free via injected ``as_of``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from job_tracker_api.domain.matching_recency import (
    RECENCY_MAX_AGE_DAYS,
    RECENCY_MAX_BONUS,
    recency_bonus,
)

NOW = datetime(2025, 6, 1, tzinfo=UTC)


def _days(n: float) -> datetime:
    return NOW - timedelta(days=n)


def test_missing_posted_at_scores_zero() -> None:
    assert recency_bonus(None, NOW) == 0.0


def test_fresh_posting_gets_max_bonus() -> None:
    assert recency_bonus(NOW, NOW) == RECENCY_MAX_BONUS


def test_future_posted_at_clamps_to_max() -> None:
    assert recency_bonus(NOW + timedelta(days=2), NOW) == RECENCY_MAX_BONUS


def test_bonus_decays_with_age() -> None:
    fresh = recency_bonus(_days(1), NOW)
    month = recency_bonus(_days(30), NOW)
    assert fresh > month > 0.0


def test_stale_posting_gets_zero() -> None:
    assert recency_bonus(_days(RECENCY_MAX_AGE_DAYS), NOW) == 0.0
    assert recency_bonus(_days(RECENCY_MAX_AGE_DAYS + 1), NOW) == 0.0
