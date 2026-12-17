"""Unit specs for scripts/single_use/r2.py exemption and scope helpers."""

from __future__ import annotations

from typing import TypedDict, Unpack

from scripts.single_use.model import Module
from scripts.single_use.r2 import (
    _is_data_module,
    _is_pass_through,
    _r2_exempt,
    _r2_in_scope,
)


class _ModKwargs(TypedDict, total=False):
    defs: tuple[str, ...]
    def_kinds: dict[str, str]
    provides: dict[str, tuple[str, str, str]]
    star_sources: list[str]
    is_init: bool
    is_test: bool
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
        provides=dict(kw.get("provides", {})),
        star_sources=list(kw.get("star_sources", [])),
    )


class TestR2InScope:
    def test_scripts_single_use_is_exempt(self) -> None:
        assert not _r2_in_scope("scripts/single_use/r2.py", "scripts/single_use/graph.py")

    def test_other_scripts_still_in_scope(self) -> None:
        assert _r2_in_scope("scripts/foo_utils.py", "scripts/foo.py")

    def test_boundary_layers_exempt(self) -> None:
        for provider in (
            "src/job_tracker_api/api/routes/jobs.py",
            "src/job_tracker_api/services/jobs.py",
        ):
            assert not _r2_in_scope(provider, "src/job_tracker_api/api/app.py")

    def test_infrastructure_root_vs_subpackage(self) -> None:
        assert not _r2_in_scope(
            "src/job_tracker_api/infrastructure/db.py",
            "src/job_tracker_api/infrastructure/db.py",
        )
        assert _r2_in_scope(
            "src/job_tracker_api/infrastructure/repositories/jobs.py",
            "src/job_tracker_api/infrastructure/repositories/jobs.py",
        )

    def test_ats_gateway_consumer_exempt(self) -> None:
        provider = "src/job_tracker_api/infrastructure/ats/greenhouse.py"
        consumer = "src/job_tracker_api/infrastructure/ats/gateway.py"
        assert not _r2_in_scope(provider, consumer)

    def test_cross_directory_out_of_scope(self) -> None:
        assert not _r2_in_scope(
            "src/job_tracker_api/domain/foo.py",
            "src/job_tracker_api/services/bar.py",
        )


class TestR2Exempt:
    def test_non_target_and_test_providers_exempt(self) -> None:
        provider = _mod("scripts/x.py", "scripts.x", target=False)
        assert _r2_exempt(provider, "scripts/x.py", "scripts/y.py")
        provider = _mod("tests/x.py", "", is_test=True)
        assert _r2_exempt(provider, "tests/x.py", "tests/y.py")

    def test_data_module_exempt(self) -> None:
        provider = _mod(
            "src/job_tracker_api/domain/lexicon.py",
            "job_tracker_api.domain.lexicon",
            defs=("WORDS",),
            def_kinds={"WORDS": "assign"},
        )
        assert _is_data_module(provider)
        assert _r2_exempt(
            provider,
            "src/job_tracker_api/domain/lexicon.py",
            "src/job_tracker_api/domain/lexicon.py",
        )


class TestIsPassThrough:
    def test_star_source_match(self) -> None:
        consumer = _mod("scripts/mid.py", "scripts.mid", star_sources=["scripts.origin"])
        provider = _mod("scripts/origin.py", "scripts.origin")
        assert _is_pass_through(consumer, provider)

    def test_provides_source_match(self) -> None:
        consumer = _mod(
            "scripts/mid.py",
            "scripts.mid",
            provides={"f": ("name", "scripts.origin", "f")},
        )
        provider = _mod("scripts/origin.py", "scripts.origin")
        assert _is_pass_through(consumer, provider)

    def test_unrelated_module_is_not_pass_through(self) -> None:
        consumer = _mod(
            "scripts/other.py",
            "scripts.other",
            provides={"f": ("name", "scripts.origin", "f")},
        )
        provider = _mod("scripts/elsewhere.py", "scripts.elsewhere")
        assert not _is_pass_through(consumer, provider)
