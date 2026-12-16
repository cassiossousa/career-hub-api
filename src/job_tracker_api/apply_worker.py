"""Apply worker: CLI entrypoint for the automated-apply pipeline.

Claims ``queued`` runs (inspect -> ``ready_for_review``), committing
after each run so a crash never loses a claimed row's outcome. Approved
runs are never claimed: submission is a manual human action on the
employer site, recorded via the ``mark_submitted`` review action — no
code path ever posts to an ATS. Shares ``ApplyRunService`` with the API
— workers and endpoints are two triggers over the same application
logic. See ``.agents/context/0029-apply-runs.md`` and
``.agents/context/0032-manual-submit.md``.

Usage::

    python -m job_tracker_api.apply_worker            # drain once
    python -m job_tracker_api.apply_worker --interval 60
"""

from __future__ import annotations

import argparse
import secrets
import time

from job_tracker_api.infrastructure.ats import HttpAtsGateway
from job_tracker_api.infrastructure.config import Settings, get_settings
from job_tracker_api.infrastructure.database import build_session_factory
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.logging import configure_logging, get_logger
from job_tracker_api.infrastructure.migrations import run_pending_migrations
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from job_tracker_api.services.factory_apply import build_apply_run_processor
from job_tracker_api.services.factory_llm import build_llm_answer_drafter

logger = get_logger(__name__)

# Jitter only needs unpredictability, not speed — SystemRandom keeps the
# bandit S311 gate honest without weakening it.
_rng = secrets.SystemRandom()


def _inspect_limiter(settings: Settings) -> ApplyInspectLimiter:
    return ApplyInspectLimiter(
        global_daily=settings.apply_inspect_global_daily_limit,
        domain_daily=settings.apply_inspect_domain_daily_limit,
    )


def drain_queue(inspect_limiter: ApplyInspectLimiter | None = None) -> int:
    """Process queued runs until empty or the daily budget is spent."""
    settings = get_settings()
    limiter = inspect_limiter if inspect_limiter is not None else _inspect_limiter(settings)
    _engine, factory = build_session_factory(settings)
    http = PoliteHttpClient()
    handled = 0
    jitter = settings.apply_inspect_jitter_seconds
    try:
        with factory() as session:
            processor = build_apply_run_processor(
                session,
                ats=HttpAtsGateway(http),
                answer_drafter=build_llm_answer_drafter(session, settings, http=http),
                inspect_limiter=limiter,
            )
            while True:
                run = processor.inspect_next()
                if run is None:
                    break
                session.commit()
                handled += 1
                logger.info("apply.inspect", run_id=run.id, status=run.status.value)
                if jitter > 0:
                    time.sleep(_rng.uniform(0, jitter))
            session.commit()
    finally:
        http.close()
    return handled


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-apply worker")
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        metavar="SECONDS",
        help="seconds between drains; 0 (default) drains once and exits",
    )
    args = parser.parse_args()
    configure_logging()
    run_pending_migrations(get_settings())
    if args.interval <= 0:
        drain_queue()
        return
    # One limiter for the process lifetime so daily caps survive ticks.
    limiter = _inspect_limiter(get_settings())
    while True:
        drain_queue(inspect_limiter=limiter)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
