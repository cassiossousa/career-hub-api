"""Import-graph resolution and the R1 rule for the single-use gate.

R2 lives in ``scripts.single_use.r2``; ``evaluate`` wires both together.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from scripts.single_use.model import Module, _FromImport, _Imp
from scripts.single_use.r2 import _r2_lines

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


@dataclass
class _Graph:
    """Resolved module index shared by the name-resolution passes."""

    modules: dict[str, Module]
    by_dotted: dict[str, str]


# ---------- dotted-name resolution ----------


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


def _is_helper_path(rel: str) -> bool:
    parts = Path(rel).parts
    stem = parts[-1].removesuffix(".py")
    if stem in _HELPER_EXACT or stem.endswith(_HELPER_SUFFIXES):
        return True
    scope_at = 2 if parts[0] == "src" else 1 if parts[0] == "scripts" else len(parts)
    return any(seg.lower() in _HELPER_DIRS for seg in parts[scope_at:-1])


# ---------- name-resolution passes ----------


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
        # star_sources only holds dotted names verified against by_dotted.
        found = _resolve_name(g, g.by_dotted[star], name, seen | {(key, name)})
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


# ---------- rules ----------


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
    return _r1_lines(modules), _r2_lines(modules, _used_by)
