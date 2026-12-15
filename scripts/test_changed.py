#!/usr/bin/env python3
"""Run only the pytest files related to working-tree changes.

Dev accelerator, NOT a gate: verify_all.py / verify_pre_push.py still run the
full suites on every push. Deterministic: git + a stdlib AST import graph,
no model, no network. Conservative by design — any change whose blast radius
cannot be proven (conftest, test helpers, non-src files) falls back to the
full unit+contract suite rather than risk a false negative.

Usage: uv run python scripts/test_changed.py [--base REF] [--staged]
       [--with-integration]
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


ROOT = Path(__file__).resolve().parents[1]
SRC_PREFIX = "src/job_tracker_api/"
# pytest suites that make up the verify_pre_push scope; integration needs
# Docker and is opt-in.
BASE_TEST_DIRS = ("tests/unit", "tests/contract")
ALL_TEST_DIRS = (*BASE_TEST_DIRS, "tests/integration")


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True)
    return out.stdout


def _git_lines(*args: str) -> list[str]:
    return [line for line in _git(*args).splitlines() if line]


def changed_files(*, staged: bool, base: str | None) -> set[str]:
    files: set[str] = set()
    if staged:
        files.update(_git_lines("diff", "--cached", "--name-only", "HEAD"))
        return files
    ref = f"{base or _default_base()}...HEAD"
    for args in (
        ("diff", "--name-only", ref),
        ("diff", "--name-only", "HEAD"),
        ("ls-files", "--others", "--exclude-standard"),
    ):
        files.update(_git_lines(*args))
    return files


def _default_base() -> str:
    try:
        return _git("merge-base", "HEAD", "origin/main").strip() or "HEAD~1"
    except subprocess.CalledProcessError:
        return "HEAD~1"


def _classify_change(rel: str) -> str:
    """module | test | ignore | fallback for one changed repo-relative path."""
    if rel.startswith("tests/load/"):
        return "ignore"  # locust load tests are not part of the pytest suite
    if rel.startswith(SRC_PREFIX) and rel.endswith(".py"):
        return "module"
    if rel.startswith("tests/") and Path(rel).name.startswith("test_"):
        return "test"
    # conftest.py, tests/support helpers, non-py files, alembic/, scripts/ —
    # blast radius unprovable: run everything.
    return "fallback"


def _collect_one(rel: str, direct: list[str], modules: set[str]) -> str | None:
    """Record one changed path; returns the fallback reason when unscoped."""
    kind = _classify_change(rel)
    if kind == "fallback":
        return rel
    if kind == "test":
        direct.append(rel)
        return None
    if kind == "module":
        name = module_name_for(rel)
        if name:
            modules.add(name)
    return None


def _collect_targets(changed: set[str]) -> tuple[list[str], set[str], str | None]:
    direct: list[str] = []
    modules: set[str] = set()
    for rel in sorted(changed):
        fallback = _collect_one(rel, direct, modules)
        if fallback is not None:
            return direct, modules, fallback
    return direct, modules, None


def select_tests(changed: set[str], *, with_integration: bool) -> tuple[list[str] | None, str]:
    """Return (pytest targets, '') or (None, fallback reason).

    targets are repo-relative paths (files or suite dirs); an empty list means
    nothing pytest-relevant changed.
    """
    dirs = ALL_TEST_DIRS if with_integration else BASE_TEST_DIRS
    direct, modules, fallback = _collect_targets(changed)
    if fallback is not None:
        return None, f"unscoped change: {fallback}"
    if not modules:
        return (direct, "") if direct else ([], "no pytest-relevant changes")
    selected = set(direct) | related_specs(modules, dirs)
    if not selected:
        return [], "no related tests"
    return sorted(selected), ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base",
        help="git ref to diff against (default: merge-base with origin/main)",
    )
    parser.add_argument("--staged", action="store_true", help="only staged changes")
    parser.add_argument(
        "--with-integration",
        action="store_true",
        help="include tests/integration (needs Docker)",
    )
    args = parser.parse_args()

    changed = changed_files(staged=args.staged, base=args.base)
    if not changed:
        print("test_changed: no changed files — nothing to run.")
        return 0

    try:
        targets, note = select_tests(changed, with_integration=args.with_integration)
    except (OSError, SyntaxError, subprocess.CalledProcessError) as exc:
        print(f"test_changed: analysis failed ({exc}); falling back to full suite.")
        targets, note = None, "analysis error"

    dirs = ALL_TEST_DIRS if args.with_integration else BASE_TEST_DIRS
    if targets is None:
        print(f"test_changed: {note} — running full {'+'.join(dirs)} suite.")
        targets = list(dirs)
    elif not targets:
        print(f"test_changed: {note}.")
        return 0
    else:
        print(f"test_changed: {len(targets)} test file(s) selected.")

    cmd = [sys.executable, "-m", "pytest", "-p", "no:randomly", *targets, "-q"]
    result = subprocess.run(cmd, cwd=ROOT)
    return result.returncode


SRC_ROOT = ROOT / "src" / "job_tracker_api"
PKG = "job_tracker_api"


def module_name_for(rel_path: str) -> str | None:
    """src/job_tracker_api/a/b.py -> job_tracker_api.a.b (None outside src)."""
    if not rel_path.startswith(SRC_PREFIX) or not rel_path.endswith(".py"):
        return None
    parts = list(Path(rel_path).with_suffix("").parts)[2:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join([PKG, *parts]) if parts else PKG


def _resolve_from(module: str, level: int, is_init: bool) -> str:
    """Resolve a relative-import base to an absolute module prefix."""
    parts = module.split(".")
    # For a regular module a.b.c the package is a.b; for __init__ (a.b) it is a.b.
    package = parts if is_init else parts[:-1]
    up = level - 1
    if up > len(package):
        return ""
    return ".".join(package[: len(package) - up]) if up else ".".join(package)


def _absolute_bases(node: ast.ImportFrom) -> list[str]:
    # Only reached for level == 0, where module is always set; "" misses PKG.
    module = node.module or ""
    if module == PKG or module.startswith(PKG + "."):
        return [module]
    return []


def _from_bases(node: ast.ImportFrom, module_name: str, is_init: bool) -> list[str]:
    """Absolute module prefixes an ImportFrom can reach."""
    if not node.level:
        return _absolute_bases(node)
    pkg_base = _resolve_from(module_name, node.level, is_init)
    if not pkg_base:
        return []
    # `from ..domain import jobs` -> package + ".domain".
    return [f"{pkg_base}.{node.module}" if node.module else pkg_base]


def _import_names(node: ast.Import) -> list[str]:
    return [a.name for a in node.names if a.name == PKG or a.name.startswith(PKG + ".")]


def _record_from_import(
    node: ast.ImportFrom, found: set[str], module_name: str, is_init: bool
) -> None:
    for base in _from_bases(node, module_name, is_init):
        found.add(base)
        # `from pkg import submodule` — the alias may name a submodule.
        found.update(f"{base}.{a.name}" for a in node.names)


def imports_of(path: Path, module_name: str) -> set[str]:
    """job_tracker_api modules reachable via this file's import statements."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    is_init = path.name == "__init__.py"
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(_import_names(node))
        elif isinstance(node, ast.ImportFrom):
            _record_from_import(node, found, module_name, is_init)
    return found


def build_src_graph() -> dict[str, set[str]]:
    """module name -> job_tracker_api modules it imports (src only)."""
    graph: dict[str, set[str]] = {}
    for path in sorted(SRC_ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        name = module_name_for(rel)
        if name is not None:  # rglob under SRC_ROOT always yields src .py paths
            graph[name] = imports_of(path, name)
    return graph


def test_files(dirs: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for d in dirs:
        root = ROOT / d
        if root.is_dir():
            files.extend(sorted(root.rglob("test_*.py")))
    return files


def _closure_hits(modules: set[str], graph: dict[str, set[str]], test_path: Path, rel: str) -> bool:
    """True when the test's transitive job_tracker_api imports hit ``modules``."""
    pending = list(imports_of(test_path, rel))
    seen: set[str] = set()
    while pending:
        mod = pending.pop()
        if mod in modules:
            return True
        if mod in seen:
            continue
        seen.add(mod)
        deps = graph.get(mod)
        if deps:
            pending.extend(deps)
    return False


def related_specs(modules: set[str], dirs: tuple[str, ...]) -> set[str]:
    """Test files whose transitive import closure hits a changed module."""
    graph = build_src_graph()
    selected: set[str] = set()
    for test_path in test_files(dirs):
        rel = test_path.relative_to(ROOT).as_posix()
        if _closure_hits(modules, graph, test_path, rel):
            selected.add(rel)
    return selected


if __name__ == "__main__":
    raise SystemExit(main())
