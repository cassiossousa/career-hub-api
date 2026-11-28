"""Ingestion worker: CLI entrypoint for scheduled/manual batch runs.

Runs every ingestible source once, or loops when ``--interval`` is given.
Shares ``IngestionService`` with the API — workers and endpoints are two
triggers over the same application logic. This module owns the worker's
transaction boundary (the API equivalent lives in ``api/dependencies.py``).
See ``.agents/context/0024-ingestion-pipeline.md``.

Usage::

    python -m job_tracker_api.ingestion_worker            # run once
    python -m job_tracker_api.ingestion_worker --interval 21600
"""

from __future__ import annotations

import argparse
import time

from job_tracker_api.domain.ingestion import IngestionRun
from job_tracker_api.infrastructure.config import get_settings
from job_tracker_api.infrastructure.database import build_session_factory
from job_tracker_api.infrastructure.logging import configure_logging, get_logger
from job_tracker_api.infrastructure.migrations import run_pending_migrations
from job_tracker_api.services.factory import build_ingestion_service

logger = get_logger(__name__)


def _log_run(run: IngestionRun) -> None:
    logger.info(
        "ingestion.run",
        source=run.source.value,
        status=run.status.value,
        fetched=run.fetched,
        inserted=run.inserted,
        updated=run.updated,
        failed=run.failed,
        error=run.error,
    )


def run_once() -> int:
    """Execute one ingestion cycle; returns the number of failed runs."""
    settings = get_settings()
    _engine, factory = build_session_factory(settings)
    with factory() as session:
        service = build_ingestion_service(session, live_fetch=settings.ingestion_live_fetch)
        runs = service.run_all(on_run=lambda _run: session.commit())
        session.commit()
    for run in runs:
        _log_run(run)
    return sum(1 for run in runs if run.status.value == "failed")


def main() -> None:
    parser = argparse.ArgumentParser(description="Job ingestion worker")
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        metavar="SECONDS",
        help="seconds between cycles; 0 (default) runs once and exits",
    )
    args = parser.parse_args()
    configure_logging()
    run_pending_migrations(get_settings())
    if args.interval <= 0:
        raise SystemExit(run_once())
    while True:
        run_once()
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
