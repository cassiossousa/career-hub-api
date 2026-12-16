"""AST extraction for the single-use gate: .py files -> Module records."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from scripts.single_use.model import Module, _FromImport, _Imp

ROOT = Path(__file__).resolve().parents[2]
SCAN_DIRS = ("src", "scripts", "tests", "alembic")


# ---------- file identity ----------


def _dotted_parts(rel: str) -> list[str]:
    parts = list(Path(rel).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return parts


def _is_src_module(parts: list[str]) -> bool:
    return len(parts) > 2 and parts[0] == "src" and parts[1] == "job_tracker_api"


def _module_dotted(rel: str) -> str:
    parts = _dotted_parts(rel)
    if _is_src_module(parts):
        return ".".join(parts[1:])
    if parts and parts[0] == "scripts":
        return ".".join(parts)
    return ""


# ---------- AST extraction ----------


def _target_names(node: ast.expr, out: set[str]) -> None:
    if isinstance(node, ast.Name):
        out.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            _target_names(elt, out)
    elif isinstance(node, ast.Starred):
        _target_names(node.value, out)


def _attr_paths(tree: ast.Module) -> list[str]:
    """Dotted ``name.attr...`` loads, e.g. ``mod.func`` in ``mod.func()``."""
    paths: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        parts: list[str] = []
        cur: ast.expr = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            paths.append(".".join([cur.id, *parts[::-1]]))
    return paths


def _assign_targets(node: ast.stmt) -> list[ast.expr]:
    if isinstance(node, ast.Assign):
        return node.targets
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [node.target]
    return []


def _register_def(node: ast.stmt, defs: set[str], def_kinds: dict[str, str]) -> None:
    """Record a module-level definition (def/class/assign) if it is one."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        defs.add(node.name)
        def_kinds[node.name] = "class" if isinstance(node, ast.ClassDef) else "func"
        return
    names: set[str] = set()
    for target in _assign_targets(node):
        _target_names(target, names)
    defs |= names
    for n in names:
        def_kinds.setdefault(n, "assign")


def _is_def_node(node: ast.stmt) -> bool:
    return isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Assign, ast.AnnAssign)
    )


def _from_entry(node: ast.ImportFrom) -> _FromImport:
    names = [(a.name, a.asname) for a in node.names]
    return (node.level, node.module, names, any(a.name == "*" for a in node.names))


def _used_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for walked in ast.walk(tree):
        if isinstance(walked, ast.Name) and isinstance(walked.ctx, ast.Load):
            names.add(walked.id)
    return names


def _defs_and_imports(
    tree: ast.Module,
) -> tuple[
    set[str],
    dict[str, str],
    list[_FromImport],
    list[_Imp],
    list[str],
    set[str],
]:
    defs: set[str] = set()
    def_kinds: dict[str, str] = {}
    from_imports: list[_FromImport] = []
    plain_imports: list[_Imp] = []
    for node in tree.body:
        if _is_def_node(node):
            _register_def(node, defs, def_kinds)
        elif isinstance(node, ast.ImportFrom):
            from_imports.append(_from_entry(node))
        elif isinstance(node, ast.Import):
            plain_imports.extend((a.name, a.asname) for a in node.names)
    return defs, def_kinds, from_imports, plain_imports, _attr_paths(tree), _used_names(tree)


# ---------- module graph construction ----------


def _iter_py_files() -> Iterator[Path]:
    for top in SCAN_DIRS:
        base = ROOT / top
        if base.is_dir():
            yield from sorted(base.rglob("*.py"))


def _module_dotted_for(path: Path) -> str:
    return _module_dotted(path.relative_to(ROOT).as_posix())


def build_modules() -> dict[str, Module]:
    modules: dict[str, Module] = {}
    for path in _iter_py_files():
        rel = path.relative_to(ROOT).as_posix()
        if "__pycache__" in rel:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        dotted = _module_dotted_for(path)
        defs, def_kinds, from_imports, plain_imports, attr_paths, used_names = _defs_and_imports(
            tree
        )
        modules[rel] = Module(
            rel=rel,
            dotted=dotted,
            is_init=path.name == "__init__.py",
            is_test=rel.startswith("tests/"),
            target=rel.startswith(("src/job_tracker_api/", "scripts/")),
            defs=defs,
            from_imports=from_imports,
            plain_imports=plain_imports,
            attr_paths=attr_paths,
            used_names=used_names,
            def_kinds=def_kinds,
        )
    return modules
