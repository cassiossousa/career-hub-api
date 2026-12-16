"""Posting-recency freshness bonus for match ranking.

Gupy-style recency weighting applied at rank time only: ``score_match``
stays clock-free (ADR 0015), so the service injects ``as_of`` and folds a
bounded bonus into the ordering key. The bonus never mutates the reported
score — it only breaks near-ties toward fresher postings.
"""

from __future__ import annotations

from datetime import datetime

# Bonus decays by half every HALF_LIFE_DAYS; postings older than
# MAX_AGE_DAYS get nothing. Cap keeps freshness from overwhelming fit.
RECENCY_MAX_BONUS = 5.0
RECENCY_HALF_LIFE_DAYS = 30.0
RECENCY_MAX_AGE_DAYS = 180.0


def recency_bonus(posted_at: datetime | None, as_of: datetime) -> float:
    """Freshness bonus in [0, RECENCY_MAX_BONUS]; 0 for missing/stale posts."""
    if posted_at is None:
        return 0.0
    age_days = (as_of - posted_at).total_seconds() / 86400.0
    if age_days < 0.0:
        age_days = 0.0
    if age_days >= RECENCY_MAX_AGE_DAYS:
        return 0.0
    decay = float(0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS))
    return RECENCY_MAX_BONUS * decay
