"""Specs for scripts/check_single_use.py graph resolution and both rules."""

from __future__ import annotations

from typing import TypedDict, Unpack

import pytest

from scripts import check_single_use as gate
from scripts.check_single_use import (
    Module,
    _is_helper_path,
    _module_dotted,
    _resolve_dotted,
    evaluate,
)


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


class TestCli:
    def test_main_clean_exits_zero(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "build_modules", dict)
        monkeypatch.setattr(gate, "evaluate", lambda modules: ([], []))
        assert gate.main() == 0
        assert "Single-use check OK" in capsys.readouterr().out

    def test_main_violations_exit_one_and_report(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(gate, "build_modules", dict)
        monkeypatch.setattr(
            gate,
            "evaluate",
            lambda modules: (
                ["scripts/x_utils.py (no consumers)"],
                ["a.py:f (only consumer: b.py)"],
            ),
        )
        assert gate.main() == 1
        err = capsys.readouterr().err
        assert "R1 helper module" in err
        assert "R2 single-consumer symbol" in err
        assert "violation(s)" in err
