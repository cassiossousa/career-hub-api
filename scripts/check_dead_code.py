#!/usr/bin/env python3
"""Dead-code / unused-symbol gate via vulture.

Scans src, scripts, tests, and alembic. ``scripts/vulture_whitelist.py`` marks
intentional dynamic references (framework magic, ``__main__`` guards) as used.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "vulture",
            "src",
            "scripts",
            "tests",
            "alembic",
            "--min-confidence",
            "80",
        ],
        cwd=ROOT,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
