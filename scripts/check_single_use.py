#!/usr/bin/env python3
"""Single-use helper gate — Python port of dev-standards check-single-use-files.

Two rules over an AST-built import graph. Targets are non-test modules under
``src/job_tracker_api`` and ``scripts``; ``tests/`` and ``alembic/`` count as
consumers only (a helper used by two specs earns its keep).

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

import ast
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("src", "scripts", "tests", "alembic")
MIN_CONSUMERS = 2
MODULE_NAME = "<module>"

_HELPER_EXACT = {
    "utils",
    "util",
    "helpers",
    "helper",
    "common",
    "shared",
    "mixins",
    "parts",
    "base",
    "lib",
}
_HELPER_SUFFIXES = tuple(f"_{name}" for name in _HELPER_EXACT)
_HELPER_DIRS = {"utils", "util", "helpers", "helper", "common", "shared", "mixins", "parts"}

_FromImport = tuple[int, str | None, list[tuple[str, str | None]], bool]
_PlainImport = tuple[str, str | None]
_Imp = tuple[str, str | None]


@dataclass
class Module:
    """One scanned .py file plus its lazily resolved import surface."""

    rel: str
    dotted: str
    is_init: bool
    is_test: bool
    target: bool
    defs: set[str] = field(default_factory=set)
    from_imports: list[_FromImport] = field(default_factory=list)
    plain_imports: list[_PlainImport] = field(default_factory=list)
    attr_paths: list[str] = field(default_factory=list)
    used_names: set[str] = field(default_factory=set)
    provides: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    star_sources: list[str] = field(default_factory=list)
    consumers: set[str] = field(default_factory=set)
    def_kinds: dict[str, str] = field(default_factory=dict)


@dataclass
class _Graph:
    """Resolved module index shared by the name-resolution passes."""

    modules: dict[str, Module]
    by_dotted: dict[str, str]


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


def _is_helper_path(rel: str) -> bool:
    parts = Path(rel).parts
    stem = parts[-1].removesuffix(".py")
    if stem in _HELPER_EXACT or stem.endswith(_HELPER_SUFFIXES):
        return True
    scope_at = 2 if parts[0] == "src" else 1 if parts[0] == "scripts" else len(parts)
    return any(seg.lower() in _HELPER_DIRS for seg in parts[scope_at:-1])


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
    list[_PlainImport],
    list[str],
    set[str],
]:
    defs: set[str] = set()
    def_kinds: dict[str, str] = {}
    from_imports: list[_FromImport] = []
    plain_imports: list[_PlainImport] = []
    for node in tree.body:
        if _is_def_node(node):
            _register_def(node, defs, def_kinds)
        elif isinstance(node, ast.ImportFrom):
            from_imports.append(_from_entry(node))
        elif isinstance(node, ast.Import):
            plain_imports.extend((a.name, a.asname) for a in node.names)
    return defs, def_kinds, from_imports, plain_imports, _attr_paths(tree), _used_names(tree)


# ---------- graph ----------


def _iter_py_files() -> Iterator[Path]:
    for top in SCAN_DIRS:
        base = ROOT / top
        if base.is_dir():
            yield from sorted(base.rglob("*.py"))


def _module_dotted_for(path: Path) -> str:
    return _module_dotted(path.relative_to(ROOT).as_posix())


def _package_parts(importer: Module) -> list[str]:
    if importer.is_init or not importer.dotted:
        package = importer.dotted
    else:
        package = importer.dotted.rsplit(".", 1)[0]
    return package.split(".") if package else []


def _join_dotted(parts: list[str], up: int, module: str | None) -> str:
    base = parts[: len(parts) - up] if up else parts
    if module:
        base = [*base, *module.split(".")]
    return ".".join(base)


def _resolve_dotted(importer: Module, level: int, module: str | None) -> str:
    """Absolute dotted base for a from-import."""
    if level == 0:
        return module or ""
    parts = _package_parts(importer)
    up = level - 1
    if up > len(parts):
        return ""
    return _join_dotted(parts, up, module)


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


def _by_dotted(modules: dict[str, Module]) -> dict[str, str]:
    return {m.dotted: rel for rel, m in modules.items() if m.dotted}


def _resolve_via_provides(
    g: _Graph,
    key: str,
    name: str,
    seen: frozenset[tuple[str, str]],
) -> tuple[str, str] | None:
    prov = g.modules[key].provides.get(name)
    if prov is None:
        return None
    kind, src_dotted, orig = prov
    src_key = g.by_dotted.get(src_dotted) if src_dotted else None
    if src_key is None:
        return None
    if kind == "module":
        return (src_key, MODULE_NAME)
    return _resolve_name(g, src_key, orig, seen | {(key, name)})


def _resolve_via_stars(
    g: _Graph,
    key: str,
    name: str,
    seen: frozenset[tuple[str, str]],
) -> tuple[str, str] | None:
    if name.startswith("_"):
        return None
    for star in g.modules[key].star_sources:
        star_key = g.by_dotted.get(star)
        if star_key is None:
            continue
        found = _resolve_name(g, star_key, name, seen | {(key, name)})
        if found is not None:
            return found
    return None


def _resolve_name(
    g: _Graph,
    key: str,
    name: str,
    seen: frozenset[tuple[str, str]],
) -> tuple[str, str] | None:
    """Follow defs -> submodule -> provides -> star sources to the real provider."""
    if (key, name) in seen:
        return None
    m = g.modules[key]
    if name in m.defs:
        return (key, name)
    if m.dotted:
        sub = g.by_dotted.get(f"{m.dotted}.{name}")
        if sub is not None:
            return (sub, MODULE_NAME)
    return _resolve_via_provides(g, key, name, seen) or _resolve_via_stars(g, key, name, seen)


def _record_use(g: _Graph, consumer_rel: str, provider: tuple[str, str]) -> None:
    """Attribute a consumer file to a resolved provider."""
    pkey, pname = provider
    g.modules[pkey].consumers.add(consumer_rel)
    if pname != MODULE_NAME:
        _used_by[(pkey, pname)].add(consumer_rel)


_used_by: dict[tuple[str, str], set[str]] = defaultdict(set)


def _bind_from(g: _Graph, m: Module, roots: dict[str, str], entry: _FromImport) -> None:
    level, base, names, _star = entry
    base_dotted = _resolve_dotted(m, level, base)
    for name, asname in names:
        if name == "*":
            continue
        bound = asname or name
        sub = g.by_dotted.get(f"{base_dotted}.{name}") if base_dotted else None
        if sub is not None:
            roots[bound] = g.modules[sub].dotted


def _bind_roots(g: _Graph, m: Module, roots: dict[str, str]) -> None:
    """Map bound names to module dotted paths for attribute-path resolution."""
    for dotted, asname in m.plain_imports:
        roots[asname or dotted.split(".")[0]] = (asname and dotted) or dotted.split(".")[0]
    for entry in m.from_imports:
        _bind_from(g, m, roots, entry)


def _walk_segments(
    g: _Graph,
    consumer: Module,
    cur: tuple[str, str],
    tail: list[str],
) -> None:
    """Walk ``cur.attr`` segments; the last resolvable attr is a symbol use."""
    cur_key, cur_dotted = cur
    for i, seg in enumerate(tail, start=1):
        sub = g.by_dotted.get(f"{cur_dotted}.{seg}")
        if sub is not None:
            cur_key, cur_dotted = sub, g.modules[sub].dotted
            continue
        if i == len(tail):
            g.modules[cur_key].consumers.add(consumer.rel)
            _used_by[(cur_key, seg)].add(consumer.rel)
        return


def _walk_attr_path(g: _Graph, consumer: Module, roots: dict[str, str], path: str) -> None:
    segs = path.split(".")
    root_dotted = roots.get(segs[0])
    if root_dotted is None:
        return
    root_key = g.by_dotted.get(root_dotted)
    if root_key is None:
        return
    _walk_segments(g, consumer, (root_key, root_dotted), segs[1:])


def _walk_attr_paths(g: _Graph, consumer: Module, roots: dict[str, str]) -> None:
    for path in consumer.attr_paths:
        _walk_attr_path(g, consumer, roots, path)


def _collect_star(g: _Graph, consumer: Module, base_dotted: str) -> None:
    if base_dotted and base_dotted in g.by_dotted:
        g.modules[g.by_dotted[base_dotted]].consumers.add(consumer.rel)
        consumer.star_sources.append(base_dotted)


def _collect_name(g: _Graph, consumer: Module, base_dotted: str, imp: _Imp) -> None:
    name, asname = imp
    bound = asname or name
    sub_dotted = f"{base_dotted}.{name}" if base_dotted else ""
    if sub_dotted and sub_dotted in g.by_dotted:
        if bound in consumer.used_names:
            g.modules[g.by_dotted[sub_dotted]].consumers.add(consumer.rel)
        else:
            consumer.provides[bound] = ("module", sub_dotted, "")
    else:
        consumer.provides[bound] = ("name", base_dotted, name)


def _collect_from(g: _Graph, consumer: Module, entry: _FromImport) -> None:
    level, base, names, star = entry
    base_dotted = _resolve_dotted(consumer, level, base)
    if star:
        _collect_star(g, consumer, base_dotted)
        return
    for imp in names:
        _collect_name(g, consumer, base_dotted, imp)


def _collect_surface(g: _Graph, consumer: Module) -> None:
    """Pass 1: provides/star sources and edges that need no name resolution."""
    for dotted, _asname in consumer.plain_imports:
        target = g.by_dotted.get(dotted)
        if target is not None:
            g.modules[target].consumers.add(consumer.rel)
    for entry in consumer.from_imports:
        _collect_from(g, consumer, entry)


def _resolve_symbol_edge(g: _Graph, consumer: Module, base_key: str | None, imp: _Imp) -> None:
    name, asname = imp
    bound = asname or name
    provider = _resolve_name(g, base_key, name, frozenset()) if base_key is not None else None
    if bound not in consumer.used_names:
        return
    if provider is not None:
        _record_use(g, consumer.rel, provider)
    elif base_key is not None:
        g.modules[base_key].consumers.add(consumer.rel)


def _resolve_from_edges(g: _Graph, consumer: Module, entry: _FromImport) -> None:
    level, base, names, _star = entry
    base_dotted = _resolve_dotted(consumer, level, base)
    base_key = g.by_dotted.get(base_dotted) if base_dotted else None
    for imp in names:
        name = imp[0]
        sub_dotted = f"{base_dotted}.{name}" if base_dotted else ""
        if sub_dotted and sub_dotted in g.by_dotted:
            continue  # module edge handled in pass 1
        _resolve_symbol_edge(g, consumer, base_key, imp)


def _resolve_edges(g: _Graph, consumer: Module) -> None:
    """Pass 2: name-level edges through the completed provides graph."""
    for entry in consumer.from_imports:
        if not entry[3]:
            _resolve_from_edges(g, consumer, entry)


def _pass1(g: _Graph, consumer: Module) -> None:
    roots: dict[str, str] = {}
    _bind_roots(g, consumer, roots)
    _walk_attr_paths(g, consumer, roots)
    _collect_surface(g, consumer)


def _r1_candidate(rel: str, m: Module) -> bool:
    return m.target and not m.is_test and _is_helper_path(rel)


def _r1_hint(count: int) -> str:
    return "no consumers" if count == 0 else f"only {count} consumer file(s)"


def _r1_lines(modules: dict[str, Module]) -> list[str]:
    lines: list[str] = []
    for rel, m in sorted(modules.items()):
        if _r1_candidate(rel, m) and len(m.consumers) < MIN_CONSUMERS:
            lines.append(f"{rel} ({_r1_hint(len(m.consumers))})")
    return lines


def _r2_exempt(provider: Module, key: str, consumer_rel: str) -> bool:
    return (
        not provider.target
        or provider.is_test
        or _is_data_module(provider)
        or not _r2_in_scope(key, consumer_rel)
    )


def _r2_line(
    modules: dict[str, Module],
    key: str,
    name: str,
    consumers: set[str],
) -> str | None:
    # Test files legitimately poke internals (white-box); R2 measures
    # production coupling only.
    prod_consumers = {c for c in consumers if not c.startswith("tests/")}
    if len(prod_consumers) != 1 or name not in modules[key].defs:
        return None
    provider = modules[key]
    consumer_rel = next(iter(prod_consumers))
    if _r2_exempt(provider, key, consumer_rel):
        return None
    return f"{provider.rel}:{name} (only consumer: {consumer_rel})"


def _r2_lines(modules: dict[str, Module]) -> list[str]:
    lines: list[str] = []
    for (key, name), consumers in sorted(_used_by.items()):
        line = _r2_line(modules, key, name, consumers)
        if line is not None:
            lines.append(line)
    return lines


def evaluate(modules: dict[str, Module]) -> tuple[list[str], list[str]]:
    """Return (r1_violations, r2_violations) as report lines."""
    g = _Graph(modules=modules, by_dotted=_by_dotted(modules))
    _used_by.clear()
    for m in modules.values():
        m.consumers.clear()
        m.provides.clear()
        m.star_sources.clear()
    for consumer in modules.values():
        _pass1(g, consumer)
    for consumer in modules.values():
        _resolve_edges(g, consumer)
    return _r1_lines(modules), _r2_lines(modules)


def _is_data_module(module: Module) -> bool:
    """Pure-table modules (assignments only, no funcs/classes) are declarative
    data — lexicons, stopword lists, bound tables — not inlinable helpers."""
    return bool(module.defs) and all(k == "assign" for k in module.def_kinds.values())


def _r2_in_scope(provider_rel: str, consumer_rel: str) -> bool:
    """Same-directory siblings only, minus boundary layers.

    ``api/`` is the HTTP contract surface, ``services/`` is the app-layer
    boundary consumed by routes/factory, and the ``infrastructure/`` root
    holds wiring plus the fetcher/parser plugin registry — a single consumer
    is legitimate in all three. Deeper infrastructure packages (``ats/``,
    ``repositories/``, …) are internal implementation where single-use
    helpers are the actual smell.
    """
    if Path(provider_rel).parent != Path(consumer_rel).parent:
        return False
    if consumer_rel == "src/job_tracker_api/infrastructure/ats/gateway.py":
        # ATS provider modules expose ``inspect`` to the gateway dispatcher —
        # the plugin registry boundary, one consumer by design.
        return False
    if provider_rel.startswith("src/job_tracker_api/api/"):
        return False
    if provider_rel.startswith("src/job_tracker_api/services/"):
        return False
    if provider_rel.startswith("src/job_tracker_api/infrastructure/"):
        # Direct children of infrastructure/ are wiring plus the
        # fetcher/parser plugin registry; only subpackages count.
        inner = provider_rel.removeprefix("src/job_tracker_api/infrastructure/")
        return "/" in inner
    return True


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
