"""Apply worker: CLI entrypoint for the automated-apply pipeline.

Claims ``queued`` runs (inspect -> ``ready_for_review``) and ``approved``
runs (submit -> ``submitted``/``failed``), committing after each run so a
crash never loses a claimed row's outcome. Shares ``ApplyRunService``
with the API — workers and endpoints are two triggers over the same
application logic. See ``docs/adr/0029-apply-runs.md``.

Usage::

    python -m job_tracker_api.apply_worker            # drain once
    python -m job_tracker_api.apply_worker --interval 60
"""

from __future__ import annotations

import argparse
import time
from typing import TYPE_CHECKING

from job_tracker_api.infrastructure.ats import HttpAtsGateway
from job_tracker_api.infrastructure.config import Settings, get_settings
from job_tracker_api.infrastructure.database import build_session_factory
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient
from job_tracker_api.infrastructure.llm import OpenAiCompatibleLlmGateway
from job_tracker_api.infrastructure.logging import configure_logging, get_logger
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.factory import (
    build_apply_answer_drafter,
    build_apply_run_processor,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = get_logger(__name__)


def _llm_drafter(
    session: Session, settings: Settings, http: PoliteHttpClient
) -> ApplyAnswerDrafter | None:
    """Build the answer drafter only when LLM is fully configured."""
    if not (
        settings.llm_base_url
        and settings.llm_api_key.get_secret_value()
        and settings.llm_model
        and settings.llm_monthly_token_budget > 0
    ):
        return None
    gateway = OpenAiCompatibleLlmGateway(
        http,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
    )
    return build_apply_answer_drafter(
        session,
        llm=gateway,
        model=settings.llm_model,
        monthly_token_budget=settings.llm_monthly_token_budget,
    )


def drain_queue() -> int:
    """Process queued+approved runs until empty; returns runs handled."""
    settings = get_settings()
    _engine, factory = build_session_factory(settings)
    http = PoliteHttpClient()
    handled = 0
    try:
        with factory() as session:
            processor = build_apply_run_processor(
                session,
                ats=HttpAtsGateway(http),
                answer_drafter=_llm_drafter(session, settings, http),
            )
            while True:
                run = processor.inspect_next()
                if run is None:
                    break
                session.commit()
                handled += 1
                logger.info("apply.inspect", run_id=run.id, status=run.status.value)
            while True:
                run = processor.submit_next()
                if run is None:
                    break
                session.commit()
                handled += 1
                logger.info("apply.submit", run_id=run.id, status=run.status.value)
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
    if args.interval <= 0:
        drain_queue()
        return
    while True:
        drain_queue()
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
