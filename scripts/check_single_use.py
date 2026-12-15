#!/usr/bin/env python3
"""Single-use helper gate — Python port of dev-standards check-single-use-files.

Two rules over an AST-built import graph (machinery in ``scripts/single_use/``).
Targets are non-test modules under ``src/job_tracker_api`` and ``scripts``;
``tests/`` and ``alembic/`` count as consumers only (a helper used by two
specs earns its keep).

- R1 helper modules: a helper-named module (``utils|helpers|common|shared|
  mixins|parts|base|lib`` — exact or underscore-suffixed in the basename, or a
  helper-named directory segment) must have >= 2 consumer files.
  ``factory*`` is deliberately not helper-named: it is the DI composition
  root, not inlined code with extra steps.
- R2 single-consumer symbols: a module-level def imported by exactly one
  *production* consumer file should be inlined into that importer or the
  modules merged — renaming ``_x`` to ``x`` does not fix single-use, it only
  hides it. Scoped to sibling modules in the same directory under ``domain/``,
  ``services/``-free internal packages, ``scripts/``, and infrastructure
  subpackages (``ats/``, ``repositories/``, …); ``api/`` and the
  ``infrastructure/`` root are boundary layers (contracts, DI wiring, the
  fetcher/parser plugin registry) where one consumer is legitimate.
  ``_private`` names are flagged under the same rule — there is no
  promote-to-public escape. Test files are excluded — white-box specs may
  poke internals; R2 measures production coupling only.

Import edges resolve absolute and relative imports, ``__init__.py``
re-exports, ``import *``, ``import x.y as z`` attribute roots, and
pass-through bindings (an imported name never referenced locally re-exports
without counting as a consumer). No allowlist — violations get fixed.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.single_use import build_modules, evaluate

__all__ = ["build_modules", "evaluate", "main"]


def main() -> int:
    modules = build_modules()
    r1, r2 = evaluate(modules)
    if not r1 and not r2:
        print(f"Single-use check OK ({len(modules)} files scanned).")
        return 0
    for line in r1:
        print(f"R1 helper module <2 consumers: {line}", file=sys.stderr)
    for line in r2:
        print(f"R2 single-consumer symbol: {line}", file=sys.stderr)
    print(
        f"FAIL: {len(r1)} helper-module and {len(r2)} single-consumer symbol violation(s). "
        "Inline the symbol into its consumer or merge the modules — "
        "renaming to public does not fix single-use.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
