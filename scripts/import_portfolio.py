#!/usr/bin/env python3
"""Import a portfolio JSON document into the Radar API via PUT /api/portfolio.

Standard library only. Reads the document from a file (or stdin with ``-``)
and sends it to the API with the bearer key from ``API_KEY``.

Usage:
    python scripts/import_portfolio.py portfolio.json
    API_URL=http://localhost:8000 API_KEY=... python scripts/import_portfolio.py - < portfolio.json
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def _fail(message: str) -> SystemExit:
    print(f"error: {message}", file=sys.stderr)
    return SystemExit(1)


def _read_document(path: str) -> dict[str, object]:
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            with open(path, encoding="utf-8") as handle:
                raw = handle.read()
    except OSError as exc:
        raise _fail(f"cannot read {path}: {exc}") from exc

    try:
        document: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _fail(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise _fail("portfolio document must be a JSON object")
    return document


def _put_portfolio(api_url: str, api_key: str, document: dict[str, object]) -> str:
    request = urllib.request.Request(  # noqa: S310
        f"{api_url}/api/portfolio",
        data=json.dumps(document).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="PUT",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            body: bytes = response.read()
            return body.decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise _fail(f"PUT /api/portfolio -> {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise _fail(f"cannot reach {api_url}: {exc.reason}") from exc


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2

    api_url = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
    api_key = os.environ.get("API_KEY", "")
    if not api_key:
        raise _fail("API_KEY environment variable is required")

    body = _put_portfolio(api_url, api_key, _read_document(argv[1]))
    print(f"portfolio imported ({len(body)} bytes response)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
