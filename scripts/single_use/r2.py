"""R2 rule: exported symbols whose module serves a single production caller.

Split from ``graph.py`` (module-length cap); consumes the ``_used_by`` edge
map that ``graph.evaluate`` populates during resolution.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from scripts.single_use.model import Module


def _is_data_module(module: Module) -> bool:
    """Pure-table modules (assignments only, no funcs/classes) are declarative
    data — lexicons, stopword lists, bound tables — not inlinable helpers."""
    return bool(module.defs) and all(k == "assign" for k in module.def_kinds.values())


def _r2_in_scope(provider_rel: str, consumer_rel: str) -> bool:
    """Same-directory siblings only, minus boundary layers.

    ``api/`` is the HTTP contract surface, ``services/`` is the app-layer
    boundary consumed by routes/factory, the ``infrastructure/`` root holds
    wiring plus the fetcher/parser plugin registry, and ``scripts/single_use/``
    is this gate's own package (``graph``/``r2`` split for the module-length
    cap) — a single consumer is legitimate in all of them. Deeper
    infrastructure packages (``ats/``, ``repositories/``, …) are internal
    implementation where single-use helpers are the actual smell.
    """
    if provider_rel.startswith("scripts/single_use/"):
        return False
    if Path(provider_rel).parent != Path(consumer_rel).parent:
        return False
    if consumer_rel == "src/job_tracker_api/infrastructure/ats/gateway.py":
        # ATS provider modules expose ``inspect`` to the gateway dispatcher —
        # the plugin registry boundary, one consumer by design.
        return False
    if provider_rel.startswith(("src/job_tracker_api/api/", "src/job_tracker_api/services/")):
        return False
    if provider_rel.startswith("src/job_tracker_api/infrastructure/"):
        # Direct children of infrastructure/ are wiring plus the
        # fetcher/parser plugin registry; only subpackages count.
        inner = provider_rel.removeprefix("src/job_tracker_api/infrastructure/")
        return "/" in inner
    return True


def _r2_exempt(provider: Module, key: str, consumer_rel: str) -> bool:
    return (
        not provider.target
        or provider.is_test
        or _is_data_module(provider)
        or not _r2_in_scope(key, consumer_rel)
    )


def _is_pass_through(consumer: Module, provider: Module) -> bool:
    """True when ``consumer`` only re-exports ``provider`` - star source or
    provides bindings - without a recorded symbol use. Mirrors the TS gate,
    where ``export ... from`` never makes the barrel a consumer of the
    underlying module."""
    # provider.dotted is always non-empty here: providers enter _used_by
    # only through by_dotted resolution, which filters empty dotted names.
    if provider.dotted in consumer.star_sources:
        return True
    return any(
        src_dotted == provider.dotted for _kind, src_dotted, _orig in consumer.provides.values()
    )


@dataclass(frozen=True)
class _R2Context:
    modules: dict[str, Module]
    symbol_consumers: dict[str, set[str]]


def _module_prod_consumers(ctx: _R2Context, key: str) -> set[str]:
    """Production files consuming the module at all: recorded symbol users
    plus module-level importers, minus pass-through re-exporters (whose
    users resolution already attributes here)."""
    provider = ctx.modules[key]
    out = set(ctx.symbol_consumers.get(key, ()))
    for rel in provider.consumers:
        consumer = ctx.modules.get(rel)
        if rel.startswith("tests/") or (
            consumer is not None and _is_pass_through(consumer, provider)
        ):
            continue
        out.add(rel)
    return out


def _r2_line(ctx: _R2Context, key: str, name: str, consumers: set[str]) -> str | None:
    # Test files legitimately poke internals (white-box); R2 measures
    # production coupling only.
    prod_consumers = {c for c in consumers if not c.startswith("tests/")}
    provider = ctx.modules[key]
    if len(prod_consumers) != 1 or name not in provider.defs:
        return None
    consumer_rel = next(iter(prod_consumers))
    # R2 targets modules that exist solely to serve one caller: a
    # single-consumer symbol inside a shared module (>= 2 production
    # consumer files) is normal export granularity, not sprawl. Mirrors
    # the TS gate's module-consumer rule.
    if _module_prod_consumers(ctx, key) != {consumer_rel}:
        return None
    if _r2_exempt(provider, key, consumer_rel):
        return None
    return f"{provider.rel}:{name} (only consumer: {consumer_rel})"


def _r2_lines(modules: dict[str, Module], used_by: dict[tuple[str, str], set[str]]) -> list[str]:
    symbol_consumers: dict[str, set[str]] = defaultdict(set)
    for (key, _name), consumers in used_by.items():
        symbol_consumers[key].update(c for c in consumers if not c.startswith("tests/"))
    ctx = _R2Context(modules=modules, symbol_consumers=symbol_consumers)
    lines: list[str] = []
    for (key, name), consumers in sorted(used_by.items()):
        line = _r2_line(ctx, key, name, consumers)
        if line is not None:
            lines.append(line)
    return lines
