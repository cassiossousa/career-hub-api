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

from scripts import check_test_layout
from scripts.architecture_ast import module_imports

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
        check_test_layout.check_test_file(path)
    violations.extend(check_test_layout.violations)
    if violations:
        print("Architecture violations:")
        for violation in violations:
            print(f"  - {violation}")
        return 1
    print(f"Architecture checks passed ({len(files)} src files, {len(test_files)} test files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
