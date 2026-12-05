#!/usr/bin/env python3
"""Docker-style structured logger for the verify gate scripts.

Format: ``[TIMESTAMP] [LEVEL] [COMPONENT] message`` — the same shape
career-hub's ``scripts/logger.mjs`` emits, with TTY color coding.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

_LEVEL_COLORS = {"INFO": "\x1b[34m", "WARN": "\x1b[33m", "ERROR": "\x1b[31m"}
_RESET = "\x1b[0m"


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _colorize(level: str, text: str) -> str:
    if not sys.stdout.isatty():
        return text
    return f"{_LEVEL_COLORS.get(level, '')}{text}{_RESET}"


def log_line(level: str, component: str, message: str) -> None:
    """Emit one ``[ts] [LEVEL] [component] message`` line."""
    stream = sys.stderr if level == "ERROR" else sys.stdout
    print(
        f"[{_timestamp()}] [{_colorize(level, level.ljust(5))}] [{component}] {message}",
        file=stream,
        flush=True,
    )
