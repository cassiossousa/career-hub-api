"""Memory budget contract test (tracemalloc).

Catches order-of-magnitude allocation regressions per request — the cheap,
deterministic stand-in for memray until sustained load justifies it.
See .agents/context/0009-toolkit-evidence-matrix.md (Layer 7 row).
"""

from __future__ import annotations

import tracemalloc

from fastapi.testclient import TestClient

# Generous bound: a request round-trip should allocate far below 64 MiB.
# The point is catching leaks/unbounded buffers, not micro-optimizing.
MAX_PEAK_BYTES = 64 * 1024 * 1024
WARMUP_REQUESTS = 3
MEASURED_REQUESTS = 10


def _exercise(client: TestClient) -> None:
    """Deterministic DB-free paths: liveness + 404 envelope."""
    client.get("/api/health")
    response = client.get("/api/nope")
    assert response.status_code == 404


def test_request_memory_stays_under_budget(client: TestClient) -> None:
    for _ in range(WARMUP_REQUESTS):
        _exercise(client)

    peak = 0
    for _ in range(MEASURED_REQUESTS):
        tracemalloc.start()
        try:
            _exercise(client)
            _, peak_now = tracemalloc.get_traced_memory()
            peak = max(peak, peak_now)
        finally:
            tracemalloc.stop()

    assert peak < MAX_PEAK_BYTES, f"peak allocation {peak / 1e6:.1f} MiB exceeds budget"
