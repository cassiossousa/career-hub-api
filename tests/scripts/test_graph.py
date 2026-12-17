"""Specs for scripts/single_use/graph.py resolution passes and both rules."""

from __future__ import annotations

from typing import TypedDict, Unpack

from scripts.single_use.graph import _is_helper_path, _resolve_dotted, evaluate
from scripts.single_use.model import Module
from scripts.single_use.scan import _module_dotted


class _ModKwargs(TypedDict, total=False):
    defs: tuple[str, ...]
    def_kinds: dict[str, str] | None
    from_imports: list[tuple[int, str | None, list[tuple[str, str | None]], bool]] | None
    plain_imports: list[tuple[str, str | None]] | None
    used: tuple[str, ...]
    is_test: bool
    is_init: bool
    target: bool


def _mod(rel: str, dotted: str, **kw: Unpack[_ModKwargs]) -> Module:
    defs = kw.get("defs", ())
    return Module(
        rel=rel,
        dotted=dotted,
        is_init=kw.get("is_init", False),
        is_test=kw.get("is_test", False),
        target=kw.get("target", True),
        defs=set(defs),
        def_kinds=kw.get("def_kinds") or dict.fromkeys(defs, "func"),
        from_imports=list(kw.get("from_imports") or []),
        plain_imports=list(kw.get("plain_imports") or []),
        used_names=set(kw.get("used", ())),
    )


def _from(module: str, *names: str) -> tuple[int, str, list[tuple[str, str | None]], bool]:
    return (0, module, [(name, None) for name in names], False)


class TestModuleIdentity:
    def test_dotted_for_src_and_scripts(self) -> None:
        assert _module_dotted("src/job_tracker_api/domain/jobs.py") == (
            "job_tracker_api.domain.jobs"
        )
        assert _module_dotted("scripts/verify_all.py") == "scripts.verify_all"
        assert _module_dotted("tests/unit/x.py") == ""

    def test_helper_path_names(self) -> None:
        assert _is_helper_path("scripts/db_utils.py")
        assert _is_helper_path("src/job_tracker_api/domain/foo_helpers.py")
        assert _is_helper_path("src/job_tracker_api/domain/common/bar.py")
        assert not _is_helper_path("src/job_tracker_api/services/factory.py")
        assert not _is_helper_path("src/job_tracker_api/domain/jobs.py")

    def test_resolve_dotted_relative_levels(self) -> None:
        pkg = _mod("src/job_tracker_api/domain/__init__.py", "job_tracker_api.domain", is_init=True)
        assert _resolve_dotted(pkg, 1, "jobs") == "job_tracker_api.domain.jobs"
        assert _resolve_dotted(pkg, 2, "x") == "job_tracker_api.x"
        assert _resolve_dotted(pkg, 0, "job_tracker_api.domain.jobs") == (
            "job_tracker_api.domain.jobs"
        )


class TestR1HelperModules:
    def test_helper_module_with_two_consumers_passes(self) -> None:
        helper = _mod("scripts/foo_utils.py", "scripts.foo_utils", defs=("f",))
        users = [
            _mod(
                "scripts/a.py",
                "scripts.a",
                from_imports=[_from("scripts.foo_utils", "f")],
                used=("f",),
            ),
            _mod(
                "scripts/b.py",
                "scripts.b",
                from_imports=[_from("scripts.foo_utils", "f")],
                used=("f",),
            ),
        ]
        r1, _ = evaluate({m.rel: m for m in [helper, *users]})
        assert r1 == []

    def test_helper_module_with_one_consumer_flagged(self) -> None:
        helper = _mod("scripts/foo_utils.py", "scripts.foo_utils", defs=("f",))
        user = _mod(
            "scripts/a.py", "scripts.a", from_imports=[_from("scripts.foo_utils", "f")], used=("f",)
        )
        r1, _ = evaluate({m.rel: m for m in [helper, user]})
        assert r1 == ["scripts/foo_utils.py (only 1 consumer file(s))"]

    def test_non_helper_module_never_flagged(self) -> None:
        mod = _mod("scripts/plain.py", "scripts.plain", defs=("f",))
        user = _mod(
            "scripts/a.py", "scripts.a", from_imports=[_from("scripts.plain", "f")], used=("f",)
        )
        r1, _ = evaluate({m.rel: m for m in [mod, user]})
        assert r1 == []


class TestR2SingleConsumerSymbols:
    def _provider_and_consumer(self, consumers: int, *, is_test: bool = False) -> dict[str, Module]:
        provider = _mod(
            "src/job_tracker_api/domain/foo.py",
            "job_tracker_api.domain.foo",
            defs=("_priv", "pub"),
        )
        mods = {provider.rel: provider}
        for i in range(consumers):
            rel = f"tests/t{i}.py" if is_test else f"src/job_tracker_api/domain/c{i}.py"
            mods[rel] = _mod(
                rel,
                f"t{i}" if is_test else f"job_tracker_api.domain.c{i}",
                from_imports=[_from("job_tracker_api.domain.foo", "_priv")],
                used=("_priv",),
                is_test=is_test,
                target=not is_test,
            )
        return mods

    def test_private_symbol_single_prod_consumer_flagged(self) -> None:
        _, r2 = evaluate(self._provider_and_consumer(1))
        expected = (
            "src/job_tracker_api/domain/foo.py:_priv "
            "(only consumer: src/job_tracker_api/domain/c0.py)"
        )
        assert r2 == [expected]

    def test_private_symbol_two_consumers_passes(self) -> None:
        _, r2 = evaluate(self._provider_and_consumer(2))
        assert r2 == []

    def test_test_only_consumer_does_not_count(self) -> None:
        # One prod consumer + one test consumer -> still exactly one prod consumer.
        mods = self._provider_and_consumer(1)
        mods["tests/t0.py"] = _mod(
            "tests/t0.py",
            "t0",
            from_imports=[_from("job_tracker_api.domain.foo", "_priv")],
            used=("_priv",),
            is_test=True,
            target=False,
        )
        _, r2 = evaluate(mods)
        assert len(r2) == 1

    def test_single_consumer_symbol_in_shared_module_passes(self) -> None:
        # _priv has one consumer but the module has two - the module earns
        # its keep, so export granularity is not sprawl.
        provider = _mod(
            "src/job_tracker_api/domain/foo.py",
            "job_tracker_api.domain.foo",
            defs=("_priv", "pub"),
        )
        solo = _mod(
            "src/job_tracker_api/domain/c0.py",
            "job_tracker_api.domain.c0",
            from_imports=[_from("job_tracker_api.domain.foo", "_priv")],
            used=("_priv",),
        )
        other = _mod(
            "src/job_tracker_api/domain/c1.py",
            "job_tracker_api.domain.c1",
            from_imports=[_from("job_tracker_api.domain.foo", "pub")],
            used=("pub",),
        )
        _, r2 = evaluate({m.rel: m for m in [provider, solo, other]})
        assert r2 == []

    def test_cross_directory_consumer_out_of_scope(self) -> None:
        provider = _mod(
            "src/job_tracker_api/domain/foo.py",
            "job_tracker_api.domain.foo",
            defs=("_priv",),
        )
        service = _mod(
            "src/job_tracker_api/services/bar.py",
            "job_tracker_api.services.bar",
            from_imports=[_from("job_tracker_api.domain.foo", "_priv")],
            used=("_priv",),
        )
        _, r2 = evaluate({provider.rel: provider, service.rel: service})
        assert r2 == []

    def test_data_module_exempt(self) -> None:
        provider = _mod(
            "src/job_tracker_api/domain/tokens.py",
            "job_tracker_api.domain.tokens",
            defs=("STOPWORDS",),
            def_kinds={"STOPWORDS": "assign"},
        )
        consumer = _mod(
            "src/job_tracker_api/domain/other.py",
            "job_tracker_api.domain.other",
            from_imports=[_from("job_tracker_api.domain.tokens", "STOPWORDS")],
            used=("STOPWORDS",),
        )
        _, r2 = evaluate({provider.rel: provider, consumer.rel: consumer})
        assert r2 == []


class TestReExports:
    def test_init_reexport_counts_consumer_of_origin(self) -> None:
        origin = _mod(
            "src/job_tracker_api/domain/foo.py", "job_tracker_api.domain.foo", defs=("f",)
        )
        init = _mod(
            "src/job_tracker_api/domain/__init__.py",
            "job_tracker_api.domain",
            is_init=True,
            from_imports=[_from("job_tracker_api.domain.foo", "f")],
        )
        consumer = _mod(
            "src/job_tracker_api/domain/c.py",
            "job_tracker_api.domain.c",
            from_imports=[_from("job_tracker_api.domain", "f")],
            used=("f",),
        )
        _, r2 = evaluate({m.rel: m for m in [origin, init, consumer]})
        # f has exactly one production consumer (c.py) -> flagged at origin.
        assert r2 == [
            "src/job_tracker_api/domain/foo.py:f (only consumer: src/job_tracker_api/domain/c.py)"
        ]

    def test_unused_import_is_not_a_consumer(self) -> None:
        provider = _mod(
            "src/job_tracker_api/domain/foo.py", "job_tracker_api.domain.foo", defs=("f",)
        )
        # Imports f but never references it -> pass-through binding, no consumer.
        reexporter = _mod(
            "src/job_tracker_api/domain/mid.py",
            "job_tracker_api.domain.mid",
            from_imports=[_from("job_tracker_api.domain.foo", "f")],
        )
        _, r2 = evaluate({provider.rel: provider, reexporter.rel: reexporter})
        assert r2 == []


class TestResolutionEdges:
    def test_resolve_dotted_non_init_and_beyond_top(self) -> None:
        mod = _mod("scripts/a/b.py", "scripts.a.b")
        assert _resolve_dotted(mod, 1, "c") == "scripts.a.c"
        assert _resolve_dotted(mod, 2, "c") == "scripts.c"
        assert _resolve_dotted(mod, 9, "c") == ""

    def test_star_import_chain_resolves_symbol(self) -> None:
        origin = _mod("scripts/origin.py", "scripts.origin", defs=("f",))
        mid = _mod(
            "scripts/mid.py",
            "scripts.mid",
            from_imports=[(0, "scripts.origin", [("*", None)], True)],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.mid", "f")],
            used=("f",),
        )
        _, r2 = evaluate({m.rel: m for m in [origin, mid, user]})
        # f resolved through mid's star source to origin; one prod consumer.
        assert r2 == ["scripts/origin.py:f (only consumer: scripts/user.py)"]

    def test_star_source_skips_private_names(self) -> None:
        origin = _mod("scripts/origin.py", "scripts.origin", defs=("_priv",))
        mid = _mod(
            "scripts/mid.py",
            "scripts.mid",
            from_imports=[(0, "scripts.origin", [("*", None)], True)],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.mid", "_priv")],
            used=("_priv",),
        )
        _, r2 = evaluate({m.rel: m for m in [origin, mid, user]})
        # Star sources never re-export privates -> no symbol edge recorded.
        assert r2 == []

    def test_module_reexport_counts_as_consumer(self) -> None:
        origin = _mod("scripts/origin_utils.py", "scripts.origin_utils", defs=("f",))
        mid = _mod(
            "scripts/mid.py",
            "scripts.mid",
            from_imports=[_from("scripts", "origin_utils")],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.mid", "origin_utils")],
            used=("origin_utils",),
        )
        r1, _ = evaluate({m.rel: m for m in [origin, mid, user]})
        # origin_utils is helper-named; the module edge through mid's
        # provides gives it exactly one consumer -> R1 flags it.
        assert r1 == ["scripts/origin_utils.py (only 1 consumer file(s))"]

    def test_provides_name_chain_resolves_to_origin(self) -> None:
        origin = _mod("scripts/origin.py", "scripts.origin", defs=("f",))
        mid = _mod(
            "scripts/mid.py",
            "scripts.mid",
            from_imports=[_from("scripts.origin", "f")],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.mid", "f")],
            used=("f",),
        )
        _, r2 = evaluate({m.rel: m for m in [origin, mid, user]})
        assert r2 == ["scripts/origin.py:f (only consumer: scripts/user.py)"]

    def test_resolution_cycle_falls_back_to_base_module(self) -> None:
        # a_utils re-exports y from b_utils and vice versa; neither defines
        # it, so name resolution cycles until the seen-guard dead-ends.
        a = _mod(
            "scripts/a_utils.py",
            "scripts.a_utils",
            defs=("real_a",),
            from_imports=[_from("scripts.b_utils", "y")],
        )
        b = _mod(
            "scripts/b_utils.py",
            "scripts.b_utils",
            defs=("real_b",),
            from_imports=[_from("scripts.a_utils", "y")],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.a_utils", "y")],
            used=("y",),
        )
        r1, r2 = evaluate({m.rel: m for m in [a, b, user]})
        # The provides cycle dead-ends; the unresolved name still counts as
        # a consumer of the base module (a_utils) for R1 purposes.
        assert r2 == []
        assert "scripts/a_utils.py (only 1 consumer file(s))" in r1

    def test_unresolved_name_counts_base_module_consumer(self) -> None:
        base = _mod("scripts/x_utils.py", "scripts.x_utils", defs=("real",))
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.x_utils", "missing")],
            used=("missing",),
        )
        r1, r2 = evaluate({base.rel: base, user.rel: user})
        assert r1 == ["scripts/x_utils.py (only 1 consumer file(s))"]
        assert r2 == []


class TestResolutionEdgeCases:
    def test_provides_chain_to_missing_module_resolves_none(self) -> None:
        # b re-exports x from a module that is not in the scanned set; the
        # provides lookup dead-ends at the missing dotted path.
        reexporter = _mod(
            "scripts/b.py",
            "scripts.b",
            from_imports=[(0, "ghost_pkg", [("x", None)], False)],
        )
        consumer = _mod(
            "scripts/c.py",
            "scripts.c",
            from_imports=[_from("scripts.b", "x")],
            used=("x",),
        )
        r1, r2 = evaluate({m.rel: m for m in [reexporter, consumer]})
        assert r1 == []
        assert r2 == []
        assert consumer.rel in reexporter.consumers

    def test_star_import_resolves_package_submodule(self) -> None:
        pkg_init = _mod("scripts/pkg/__init__.py", "scripts.pkg", is_init=True)
        sub = _mod("scripts/pkg/sub.py", "scripts.pkg.sub", defs=("f",))
        star_importer = _mod(
            "scripts/p.py",
            "scripts.p",
            from_imports=[(0, "scripts.pkg", [], True)],
        )
        user = _mod(
            "scripts/user.py",
            "scripts.user",
            from_imports=[_from("scripts.p", "sub")],
            used=("sub",),
        )
        r1, r2 = evaluate({m.rel: m for m in [pkg_init, sub, star_importer, user]})
        assert r1 == []
        assert r2 == []
        assert user.rel in sub.consumers
