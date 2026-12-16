#!/usr/bin/env python3
"""Export the deterministic OpenAPI schema to openapi.json.

Used by the CI snapshot-diff gate: regenerate and diff against the committed
file — drift fails unless the snapshot is updated in the same change (same
ritual as the frontend visual baselines). See
.agents/context/0009-toolkit-evidence-matrix.md.

Usage:
    python scripts/export_openapi.py          # (re)write openapi.json
    python scripts/export_openapi.py --check  # fail if committed file is stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "openapi.json"

# Dummy-but-valid settings: engine creation is lazy, so no DB connection occurs.
DUMMY_DATABASE_URL = "postgresql+psycopg://user:pass@localhost:5432/job_tracker"
DUMMY_API_KEY = "export-openapi-key-0123456789abcdef012345"


def _render_schema() -> str:
    from pydantic import SecretStr

    from job_tracker_api.api.application import create_app
    from job_tracker_api.infrastructure.config import Settings

    settings = Settings(
        database_url=SecretStr(DUMMY_DATABASE_URL),
        api_key=SecretStr(DUMMY_API_KEY),
        environment="development",
        _env_file=None,
    )
    app = create_app(settings)
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the committed openapi.json matches the generated schema.",
    )
    args = parser.parse_args()

    rendered = _render_schema()
    if args.check:
        if not OUTPUT.exists():
            print("openapi.json is missing; run scripts/export_openapi.py", file=sys.stderr)
            return 1
        current = OUTPUT.read_text(encoding="utf-8")
        if current != rendered:
            print(
                "openapi.json is stale. Regenerate with "
                "`uv run python scripts/export_openapi.py` and commit the diff.",
                file=sys.stderr,
            )
            return 1
        print("openapi.json is up to date.")
        return 0

    # newline="" disables Windows \n -> \r\n translation: the committed
    # snapshot is LF on every platform (byte-compared downstream).
    OUTPUT.write_text(rendered, encoding="utf-8", newline="")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
