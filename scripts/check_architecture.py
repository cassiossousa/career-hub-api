#!/usr/bin/env python3
"""AST-level architectural boundary checks for src/job_tracker_api.

Complements import-linter (which checks import graphs) with rules that are
awkward to express as contracts: stdlib-only domain, framework confinement,
and the single env-var reader. See .agents/context/0006-static-analysis-toolchain.md.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "job_tracker_api"
TESTS = ROOT / "tests"

STDLIB = sys.stdlib_module_names
FRAMEWORK_PREFIXES = ("fastapi", "starlette", "uvicorn")
PERSISTENCE_MODULES = {
    "job_tracker_api.infrastructure.models",
    "job_tracker_api.infrastructure.repositories",
}
PERSISTENCE_PREFIXES = tuple(f"{name}." for name in PERSISTENCE_MODULES)
LAYER_DIRS = {"api", "services", "infrastructure", "domain"}

violations: list[str] = []


def _is_type_checking_test(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _type_checking_node_ids(tree: ast.AST) -> set[int]:
    """Ids of nodes inside `if TYPE_CHECKING:` blocks (type-only imports)."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and _is_type_checking_test(node.test):
            for sub in ast.walk(node):
                skip.add(id(sub))
    return skip


def module_imports(tree: ast.AST) -> list[str]:
    """Runtime-imported module names, skipping ``TYPE_CHECKING`` blocks."""
    type_only = _type_checking_node_ids(tree)
    modules: list[str] = []
    for node in ast.walk(tree):
        if id(node) in type_only:
            continue
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


def _forbid(rel: Path, module: str, reason: str) -> None:
    violations.append(f"{rel}: {reason} '{module}'")


def _check_domain(rel: Path, module: str) -> None:
    intra_domain = module.startswith("job_tracker_api.domain.")
    top = module.split(".")[0]
    if top not in STDLIB and not intra_domain:
        _forbid(rel, module, "domain imports non-stdlib")
    if module.startswith("job_tracker_api.") and not intra_domain:
        _forbid(rel, module, "domain imports project module")


def _check_services(rel: Path, module: str) -> None:
    top = module.split(".")[0]
    if top in FRAMEWORK_PREFIXES or top in {"sqlalchemy", "pydantic"}:
        _forbid(rel, module, "services imports forbidden")
    if module.startswith("job_tracker_api.api"):
        _forbid(rel, module, "services imports api")


def _check_infrastructure(rel: Path, module: str) -> None:
    top = module.split(".")[0]
    if top in FRAMEWORK_PREFIXES:
        _forbid(rel, module, "infrastructure imports web framework")
    is_config = len(rel.parts) > 1 and rel.parts[1] == "config.py"
    if top == "pydantic" and not is_config:
        _forbid(rel, module, "infrastructure imports pydantic outside config.py")
    if module.startswith(("job_tracker_api.api", "job_tracker_api.services")):
        _forbid(rel, module, "infrastructure imports upward")


def _check_api(rel: Path, module: str) -> None:
    top = module.split(".")[0]
    if (
        module in PERSISTENCE_MODULES
        or module.startswith(PERSISTENCE_PREFIXES)
        or top == "sqlalchemy"
    ):
        _forbid(rel, module, "api imports persistence")


def _check_root(rel: Path, module: str) -> None:
    if module.split(".")[0] == "sqlalchemy":
        _forbid(rel, module, "entrypoint imports sqlalchemy")


LAYER_CHECKS: dict[str, Callable[[Path, str], None]] = {
    "domain": _check_domain,
    "services": _check_services,
    "infrastructure": _check_infrastructure,
    "api": _check_api,
    "root": _check_root,
}


def _is_environ_access(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id == "os"
    )


def _is_getenv_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "getenv"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "os"
    )


def _check_env_access(rel: Path, tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if _is_environ_access(node) or _is_getenv_call(node):
            lineno = node.lineno if isinstance(node, ast.expr) else 0
            violations.append(
                f"{rel}: os.environ/os.getenv outside config boundary (line {lineno})"
            )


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


def check_file(path: Path) -> None:
    rel = path.relative_to(SRC)
    layer = rel.parts[0] if rel.parts[0] in LAYER_DIRS else "root"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for module in module_imports(tree):
        LAYER_CHECKS[layer](rel, module)
    if not (layer == "infrastructure" and rel.name == "config.py"):
        _check_env_access(rel, tree)


def main() -> int:
    files = sorted(SRC.rglob("*.py"))
    for path in files:
        check_file(path)
    test_files = sorted(TESTS.rglob("*.py"))
    for path in test_files:
        check_test_file(path)
    if violations:
        print("Architecture violations:")
        for violation in violations:
            print(f"  - {violation}")
        return 1
    print(f"Architecture checks passed ({len(files)} src files, {len(test_files)} test files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
