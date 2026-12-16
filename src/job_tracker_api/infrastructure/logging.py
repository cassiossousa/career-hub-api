"""Structured JSON logging via structlog.

Replaces scattered ``print()``/``logging`` calls with context-bound JSON logs
(request_id, etc.). Adopter evidence: .agents/context/0009-toolkit-evidence-matrix.md.
"""

from __future__ import annotations

import logging
from typing import cast

import structlog
import structlog.typing


def configure_logging() -> None:
    """Configure structlog for JSON output on stdout. Idempotent."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.typing.FilteringBoundLogger:
    return cast(structlog.typing.FilteringBoundLogger, structlog.get_logger(name))
