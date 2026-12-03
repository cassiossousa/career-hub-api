#!/usr/bin/env python3
"""Test-tree layout checks for ``scripts/check_architecture.py``.

tests/ mirrors src/job_tracker_api by layer; unit specs may only import
downward (domain <- services <- api <- infrastructure) and support helpers
may only import domain. Split out to keep the architecture gate under the
module-length limit.
"""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.architecture_ast import module_imports

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "job_tracker_api"
TESTS = ROOT / "tests"

violations: list[str] = []

UNIT_LAYERS = ("domain", "services", "api", "infrastructure")
UNIT_ALLOWED_PREFIXES: dict[str, tuple[str, ...]] = {
    "domain": ("job_tracker_api.domain",),
    "services": ("job_tracker_api.services", "job_tracker_api.domain"),
    "api": (
        "job_tracker_api.api",
        "job_tracker_api.services",
        "job_tracker_api.domain",
    ),
    "infrastructure": ("job_tracker_api.infrastructure", "job_tracker_api.domain"),
}
SUPPORT_ALLOWED_PREFIXES = ("job_tracker_api.domain",)


def _allowed(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(module == p or module.startswith(f"{p}.") for p in prefixes)


def _check_unit_imports(rel: Path, layer: str, modules: list[str]) -> None:
    for module in modules:
        if module.startswith("job_tracker_api.") and not _allowed(
            module, UNIT_ALLOWED_PREFIXES[layer]
        ):
            violations.append(f"{rel}: tests/unit/{layer} may not import '{module}'")


def _has_src_module(layer: str, stem: str) -> bool:
    # Test files mirror a src module: test_<module>.py, optionally with a
    # single topic suffix (test_<module>_<topic>.py) for split suites.
    candidates = [stem]
    if "_" in stem:
        candidates.append(stem.rsplit("_", 1)[0])
    return any(
        (SRC / layer / f"{candidate}.py").is_file()
        or (SRC / layer / candidate / "__init__.py").is_file()
        for candidate in candidates
    )


def _check_unit_test(rel: Path, layer: str, path: Path, modules: list[str]) -> None:
    _check_unit_imports(rel, layer, modules)
    if not path.name.startswith("test_"):
        return
    stem = path.name.removeprefix("test_").removesuffix(".py")
    if not _has_src_module(layer, stem):
        violations.append(f"{rel}: no matching src/job_tracker_api/{layer}/{stem} module")


def _unit_layer(parts: tuple[str, ...], path: Path) -> str | None:
    """Layer name for tests/unit/<layer>/<file>.py paths, else ``None``."""
    if len(parts) != 3 or parts[0] != "unit" or path.suffix != ".py":
        return None
    layer = parts[1]
    return layer if layer in UNIT_LAYERS else None


def _check_test_imports(rel: Path, modules: list[str]) -> None:
    for module in modules:
        if module.startswith("tests.unit."):
            violations.append(f"{rel}: test imports private unit module '{module}'")


def _check_support_imports(rel: Path, modules: list[str]) -> None:
    for module in modules:
        if module.startswith("job_tracker_api.") and not _allowed(module, SUPPORT_ALLOWED_PREFIXES):
            violations.append(f"{rel}: tests.support may only import domain")


def check_test_file(path: Path) -> None:
    """Enforce the mirrored unit-test layout and downward-only test imports."""
    rel = path.relative_to(ROOT)
    parts = path.relative_to(TESTS).parts
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules = module_imports(tree)
    _check_test_imports(rel, modules)

    layer = _unit_layer(parts, path)
    if parts[0] == "unit" and layer is None and path.name != "__init__.py":
        violations.append(f"{rel}: unit tests must live at tests/unit/<layer>/")
        return
    if layer is not None:
        _check_unit_test(rel, layer, path, modules)
    elif parts[0] == "support":
        _check_support_imports(rel, modules)
