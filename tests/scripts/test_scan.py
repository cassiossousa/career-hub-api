"""Specs for scripts/single_use/scan.py AST extraction and module identity."""

from __future__ import annotations

import ast

from scripts.single_use import scan
from scripts.single_use.scan import _defs_and_imports, _module_dotted


def _tree(source: str) -> ast.Module:
    return ast.parse(source)


class TestModuleIdentity:
    def test_dotted_for_src_and_scripts(self) -> None:
        assert _module_dotted("src/job_tracker_api/domain/jobs.py") == (
            "job_tracker_api.domain.jobs"
        )
        assert _module_dotted("scripts/verify_all.py") == "scripts.verify_all"
        assert _module_dotted("scripts/single_use/graph.py") == "scripts.single_use.graph"
        assert _module_dotted("tests/unit/x.py") == ""
        assert _module_dotted("src/job_tracker_api/domain/__init__.py") == (
            "job_tracker_api.domain"
        )


class TestDefsAndImports:
    def test_collects_defs_kinds_and_imports(self) -> None:
        tree = _tree(
            "import os\n"
            "import scripts.foo as f\n"
            "from scripts.bar import baz, qux as q\n"
            "CONST = 1\n"
            "def fn(): ...\n"
            "class Klass: ...\n"
            "result = fn()\n"
        )
        defs, def_kinds, from_imports, plain_imports, _attr, used = _defs_and_imports(tree)
        assert defs == {"CONST", "fn", "Klass", "result"}
        assert def_kinds == {
            "CONST": "assign",
            "fn": "func",
            "Klass": "class",
            "result": "assign",
        }
        assert plain_imports == [("os", None), ("scripts.foo", "f")]
        assert from_imports == [(0, "scripts.bar", [("baz", None), ("qux", "q")], False)]
        assert "fn" in used

    def test_star_import_flagged(self) -> None:
        tree = _tree("from scripts.pkg import *\n")
        _defs, _kinds, from_imports, _plain, _attr, _used = _defs_and_imports(tree)
        assert from_imports[0][3] is True

    def test_attr_paths_and_used_names(self) -> None:
        tree = _tree("import scripts.mod\nscripts.mod.run()\n")
        _defs, _kinds, _from, _plain, attr_paths, used = _defs_and_imports(tree)
        assert "scripts.mod.run" in attr_paths
        assert "scripts" in used


class TestBuildModules:
    def test_scans_repo_and_marks_fields(self) -> None:
        modules = scan.build_modules()
        assert modules, "expected the repo scan to find modules"
        sample = modules["scripts/check_single_use.py"]
        assert sample.dotted == "scripts.check_single_use"
        assert sample.target is True
        assert sample.is_test is False
        assert "main" in sample.defs
        tests_mod = modules["tests/scripts/test_model.py"]
        assert tests_mod.is_test is True
        assert tests_mod.target is False

    def test_tuple_and_starred_assign_targets(self) -> None:
        tree = _tree("a, b = 1, 2\nc, *rest = [1, 2, 3]\n")
        defs, def_kinds, _f, _p, _attr, _used = _defs_and_imports(tree)
        assert defs == {"a", "b", "c", "rest"}
        assert def_kinds["rest"] == "assign"

    def test_ann_assign_with_and_without_value(self) -> None:
        tree = _tree("x: int = 1\ny: int\n")
        defs, def_kinds, _f, _p, _attr, _used = _defs_and_imports(tree)
        assert defs == {"x"}
        assert def_kinds == {"x": "assign"}

    def test_build_modules_skips_pycache(self) -> None:
        probe = scan.ROOT / "tests" / "scripts" / "__pycache__" / "probe_su.py"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("MARKER = 1\n", encoding="utf-8")
        try:
            modules = scan.build_modules()
        finally:
            probe.unlink(missing_ok=True)
        assert not any("__pycache__" in rel for rel in modules)
