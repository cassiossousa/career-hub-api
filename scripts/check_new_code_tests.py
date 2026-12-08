#!/usr/bin/env python3
"""Diff-aware regression-test gate (ADR 0043).

Changed ``src/job_tracker_api/**.py`` and ``scripts/**.py`` files must ship a
mapped ``tests/**/test_*.py`` in the SAME DIFF with a real test — a ``test_*``
function holding an ``ast.Assert`` or ``pytest.raises``/``pytest.fail``/
``self.fail`` call (``pass`` stubs don't count). Mapping and exemption rules
live in ``scripts/new_code_test_rules.py``; barrel ``__init__.py``,
``tests/``, ``alembic/``, ``docs/``, ``.agents/``, ``.github/`` and non-Python
files are exempt; ``.regression-gate-allowlist.json`` exempts paths
(``reason`` mandatory). No base ref -> skip + exit 0
(``check_single_migration.py`` precedent). ``--staged`` judges only
``git diff --cached`` for the pre-commit hook.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import check_gate_lib as gate_lib
from scripts import new_code_test_rules as rules
from scripts.new_code_test_rules import (
    is_target as is_target,
)
from scripts.new_code_test_rules import (
    mapped_test_candidates as mapped_test_candidates,
)
from scripts.new_code_test_rules import (
    src_test_tokens as src_test_tokens,
)
from scripts.new_code_test_rules import (
    test_file_has_real_assertions as test_file_has_real_assertions,
)

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_PREFIX = rules.SCRIPTS_PREFIX
TESTS_PREFIX = rules.TESTS_PREFIX
ALLOWLIST_RELPATH = ".regression-gate-allowlist.json"


_git = gate_lib.git
_merge_base = gate_lib.merge_base
_split_paths = gate_lib.split_paths


def changed_files(base: str) -> set[str]:
    cmds = [
        ("diff", "--name-only", "--diff-filter=ACMR", f"{base}...HEAD"),
        ("diff", "--name-only", "--diff-filter=ACMR", "HEAD"),
        ("ls-files", "--others", "--exclude-standard"),
    ]
    return set().union(*(_split_paths(_git(*cmd)) for cmd in cmds))


def staged_files() -> set[str]:
    """Files staged for the pending commit (``git diff --cached``).

    Pre-commit mode: judges exactly what will be committed - unstaged and
    untracked work cannot satisfy or trigger the gate.
    """
    return _split_paths(_git("diff", "--cached", "--name-only", "--diff-filter=ACMR"))


def _expected_description(target: str) -> str:
    if target.startswith(SCRIPTS_PREFIX):
        return f"{TESTS_PREFIX}scripts/test_{PurePosixPath(target).stem}.py"
    return " or ".join(f"{TESTS_PREFIX}**/test_*{t}*.py" for t in sorted(src_test_tokens(target)))


def _has_real_test(target: str, changed: set[str], root: Path) -> bool:
    return any(
        test_file_has_real_assertions(root / c) for c in mapped_test_candidates(target, changed)
    )


@dataclass(frozen=True)
class AllowlistEntry:
    path: str
    reason: str


def _parse_allowlist_item(item: object, index: int) -> tuple[AllowlistEntry | None, str | None]:
    """One allowlist item -> ``(entry, None)`` or ``(None, error)``."""
    entry = item if isinstance(item, dict) else {}
    path, reason = entry.get("path"), entry.get("reason")
    if not isinstance(path, str) or not path:
        return None, f"allowlist entry #{index}: missing/empty 'path'"
    if not isinstance(reason, str) or not reason.strip():
        return None, f"allowlist entry {path!r}: missing/empty 'reason'"
    return AllowlistEntry(path=path, reason=reason), None


def load_allowlist(path: Path) -> tuple[list[AllowlistEntry], list[str]]:
    """Parse the allowlist JSON; malformed entries become gate failures."""
    if not path.is_file():
        return [], []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"allowlist {path.name}: unreadable JSON ({exc})"]
    if not isinstance(raw, list):
        return [], [f"allowlist {path.name}: top level must be a JSON array"]
    parsed = [_parse_allowlist_item(item, i) for i, item in enumerate(raw)]
    entries = [entry for entry, _ in parsed if entry is not None]
    errors = [error for _, error in parsed if error is not None]
    return entries, errors


EvalResult = tuple[list[str], list[str], int]


def _unmatched_warnings(entries: list[AllowlistEntry], matched: set[int]) -> list[str]:
    return [
        f"allowlist entry matched no target in this diff: {e.path}"
        for i, e in enumerate(entries)
        if i not in matched
    ]


def evaluate(changed: set[str], *, root: Path, allowlist_file: Path) -> EvalResult:
    """Return (failures, warnings, checked-target-count) for a changed set."""
    entries, errors = load_allowlist(allowlist_file)
    failures = list(errors)
    matched: set[int] = set()
    targets = sorted(path for path in changed if is_target(path, root=root))
    for target in targets:
        covering = [i for i, e in enumerate(entries) if rules.allowlist_covers(e.path, target)]
        if covering:
            matched.update(covering)
            continue
        if not _has_real_test(target, changed, root):
            failures.append(f"{target} — expected test: {_expected_description(target)}")
    return failures, _unmatched_warnings(entries, matched), len(targets)


def collect_changed(args: argparse.Namespace) -> tuple[set[str] | None, int]:
    """Resolve the changed set; ``(None, code)`` means skip or hard-fail."""
    if args.staged:
        try:
            return staged_files(), 0
        except subprocess.CalledProcessError as exc:
            print(f"FAIL: git diff --cached failed: {exc}")
            return None, 1
    base = args.base or _merge_base()
    if base is None:
        print("No base ref found; regression check skipped (verify_all pre-push enforces it).")
        return None, 0
    try:
        return changed_files(base), 0
    except subprocess.CalledProcessError as exc:
        print(f"FAIL: git diff against {base!r} failed: {exc}")
        return None, 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="base ref to diff against (default: merge-base)")
    parser.add_argument("--staged", action="store_true", help="judge only staged files")
    parser.add_argument("--allowlist", default=str(ROOT / ALLOWLIST_RELPATH))
    args = parser.parse_args(argv)

    changed, code = collect_changed(args)
    if changed is None:
        return code

    failures, warnings, checked = evaluate(changed, root=ROOT, allowlist_file=Path(args.allowlist))
    if warnings:
        print("\n".join(f"WARN: {w}" for w in warnings))
    if failures:
        print("FAIL: changed code is missing a regression test in the same diff:")
        print("\n".join(f"  - {f}" for f in failures))
        print(f"Add a mapped test under tests/ or a justified {ALLOWLIST_RELPATH} entry.")
        return 1
    print(f"New-code regression gate passed ({checked} target file(s) covered).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
