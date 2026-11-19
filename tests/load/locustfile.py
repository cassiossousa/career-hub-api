"""Locust smoke load test for the public health endpoints.

Run:  locust -f tests/load/locustfile.py --host http://127.0.0.1:8000
Env:  LOCUST_API_KEY must hold a valid bearer key; LOCUST_USERS/LOCUST_SPAWN_RATE
      control concurrency. Nightly CI runs this non-blocking (see .github/workflows/load.yml).
"""

from __future__ import annotations

import os

from locust import HttpUser, between, task

API_KEY = os.environ.get("LOCUST_API_KEY", "")
HEADERS = {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}


class HealthUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task(3)
    def liveness(self) -> None:
        self.client.get("/api/health", name="GET /api/health")

    @task(1)
    def readiness(self) -> None:
        self.client.get("/api/readyz", name="GET /api/readyz")
