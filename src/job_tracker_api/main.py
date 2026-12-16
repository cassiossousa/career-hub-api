"""Uvicorn entrypoint."""

from __future__ import annotations

import uvicorn

from job_tracker_api.api.application import create_app
from job_tracker_api.infrastructure.config import get_settings
from job_tracker_api.infrastructure.migrations import run_pending_migrations

settings = get_settings()
run_pending_migrations(settings)
app = create_app(settings)

if __name__ == "__main__":
    uvicorn.run(
        app,
        # Bind all interfaces: the container/host is the trust boundary.
        host="0.0.0.0",  # noqa: S104  # nosec B104
        port=settings.port,
    )
