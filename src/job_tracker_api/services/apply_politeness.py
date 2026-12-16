"""Daily caps for automated ATS inspections (apply-worker politeness).

The worker is the only caller of ``AtsGateway.inspect``; this limiter
bounds how many inspections it may start per day — globally and per
target domain — so a large queue cannot hammer employer sites. Counts
are in-memory per worker process: a restart resets them, which is an
accepted v1 trade-off (the caps are a politeness floor, not a billing
control). ``<= 0`` disables a cap. See ``.agents/context/0034-apply-worker-politeness.md``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from urllib.parse import urlparse


class ApplyInspectDeferred(Exception):
    """Raised when the daily inspection budget is exhausted; run is re-queued."""


class ApplyInspectLimiter:
    """Check-and-record daily inspection budget per domain and globally."""

    def __init__(
        self,
        *,
        global_daily: int,
        domain_daily: int,
        clock: Callable[[], date] | None = None,
    ) -> None:
        self._global_daily = global_daily
        self._domain_daily = domain_daily
        self._clock = clock if clock is not None else lambda: datetime.now(UTC).date()
        self._day: date | None = None
        self._global_count = 0
        self._domain_counts: dict[str, int] = {}

    @staticmethod
    def _domain_of(url: str) -> str:
        parsed = urlparse(url)
        return (parsed.hostname or parsed.netloc or url).lower()

    def _rollover(self) -> None:
        today = self._clock()
        if today != self._day:
            self._day = today
            self._global_count = 0
            self._domain_counts = {}

    def try_acquire(self, url: str) -> bool:
        """Reserve one inspection slot for ``url``'s domain; False when capped."""
        self._rollover()
        domain = self._domain_of(url)
        if self._global_daily > 0 and self._global_count >= self._global_daily:
            return False
        if self._domain_daily > 0 and self._domain_counts.get(domain, 0) >= self._domain_daily:
            return False
        self._global_count += 1
        self._domain_counts[domain] = self._domain_counts.get(domain, 0) + 1
        return True
