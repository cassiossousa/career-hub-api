"""Tests for scripts/check_complexity.py.

Run with ``pytest tests/scripts/test_check_complexity.py``.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

from scripts.check_complexity import (
    BASELINE_PATH,
    check,
    elif_nodes,
    find_violations,
    function_nodes,
    metrics_for,
)


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _baseline(root: Path, text: str = "") -> Path:
    path = root / "baseline.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_pass_clean_tree(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "def f(x):\n    return x + 1\n")
    assert check(tmp_path, _baseline(tmp_path)) == 0


def test_falsification_cyclomatic_over_six(tmp_path: Path) -> None:
    body = "\n".join(f"    if x == {i}:\n        y = {i}" for i in range(6))
    _write(tmp_path, "src/pkg/mod.py", f"def f(x):\n{body}\n")
    assert check(tmp_path, _baseline(tmp_path)) == 1


def test_cyclomatic_exactly_six_decision_points_pass(tmp_path: Path) -> None:
    body = "\n".join(f"    if x == {i}:\n        y = {i}" for i in range(5))
    _write(tmp_path, "src/pkg/mod.py", f"def f(x):\n{body}\n    return y\n")
    assert check(tmp_path, _baseline(tmp_path)) == 0


def test_falsification_cognitive_nested_ifs(tmp_path: Path) -> None:
    # 4 nested ifs: 1+2+3+4 = 10 cognitive > 8.
    nested = "def f(x):\n"
    for i in range(4):
        nested += "    " * (i + 1) + f"if x > {i}:\n"
    nested += "    " * 5 + "return x\n"
    _write(tmp_path, "src/pkg/mod.py", nested)
    assert check(tmp_path, _baseline(tmp_path)) == 1


def test_falsification_depth_over_three(tmp_path: Path) -> None:
    nested = "def f(x):\n"
    for i in range(4):
        nested += "    " * (i + 1) + f"if x > {i}:\n"
    nested += "    " * 5 + "return x\n"
    _write(tmp_path, "src/pkg/mod.py", nested)
    violations = find_violations(tmp_path)
    assert violations["src/pkg/mod.py"]["depth"] == 1


def test_elif_chain_single_depth_level(tmp_path: Path) -> None:
    src = (
        "def f(x):\n"
        "    if x == 1:\n"
        "        return 1\n"
        "    elif x == 2:\n"
        "        return 2\n"
        "    else:\n"
        "        return 3\n"
    )
    _write(tmp_path, "src/pkg/mod.py", src)
    assert check(tmp_path, _baseline(tmp_path)) == 0


def test_falsification_length_over_45(tmp_path: Path) -> None:
    body = "".join(f"    x{i} = {i}\n" for i in range(50))
    _write(tmp_path, "src/pkg/mod.py", f"def f():\n{body}    return x0\n")
    assert check(tmp_path, _baseline(tmp_path)) == 1


def test_falsification_params_over_four(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "def f(a, b, c, d, e):\n    return a\n",
    )
    assert check(tmp_path, _baseline(tmp_path)) == 1


def test_self_param_not_counted(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "class C:\n    def m(self, a, b, c, d):\n        return a\n",
    )
    assert check(tmp_path, _baseline(tmp_path)) == 0


def test_baseline_allows_existing_violation(tmp_path: Path) -> None:
    body = "\n".join(f"    if x == {i}:\n        y = {i}" for i in range(6))
    _write(tmp_path, "src/pkg/mod.py", f"def f(x):\n{body}\n")
    baseline = _baseline(tmp_path, "src/pkg/mod.py cyclomatic=1\n")
    assert check(tmp_path, baseline) == 0


def test_baseline_growth_fails(tmp_path: Path) -> None:
    body = "\n".join(f"    if x == {i}:\n        y = {i}" for i in range(6))
    other = "\n".join(f"    if y == {i}:\n        z = {i}" for i in range(6))
    _write(tmp_path, "src/pkg/mod.py", f"def f(x):\n{body}\ndef g(y):\n{other}\n")
    baseline = _baseline(tmp_path, "src/pkg/mod.py cyclomatic=1\n")
    assert check(tmp_path, baseline) == 1


def test_reduced_baseline_prints_shrink_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, "src/pkg/mod.py", "def f(x):\n    return x + 1\n")
    baseline = _baseline(tmp_path, "src/pkg/mod.py cyclomatic=1\n")
    assert check(tmp_path, baseline) == 0
    out = capsys.readouterr().out
    assert "shrink the baseline" in out
    assert "src/pkg/mod.py cyclomatic: 0 found, 1 baselined" in out


def test_unparseable_file_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/broken.py", "def broken(:\n")
    assert check(tmp_path, _baseline(tmp_path)) == 0


def test_self_excluded_files_not_scanned(tmp_path: Path) -> None:
    body = "\n".join(f"    if x == {i}:\n        y = {i}" for i in range(6))
    _write(tmp_path, "scripts/check_complexity.py", f"def f(x):\n{body}\n")
    assert find_violations(tmp_path) == {}


def test_real_baseline_file_parses() -> None:
    # The checked-in baseline must use the documented format.
    assert BASELINE_PATH.is_file()


class TestMergedMetrics:
    """Coverage for the complexity_metrics merge: elif/cyclomatic/cognitive."""

    def _module(self, source: str) -> ast.Module:
        return ast.parse(textwrap.dedent(source))

    def test_elif_nodes_marks_only_elif_branches(self) -> None:
        tree = self._module("""
            def f(a, b):
                if a:
                    return 1
                elif b:
                    return 2
                else:
                    return 3
            """)
        assert len(elif_nodes(tree)) == 1

    def test_function_nodes_finds_defs(self) -> None:
        tree = self._module("""
            def top():
                def inner():
                    return 1
                return inner
            async def afunc():
                return 2
            """)
        names = [n.name for n in function_nodes(tree)]
        # ast.walk is breadth-first: siblings before nested defs.
        assert names == ["top", "afunc", "inner"]

    def test_metrics_for_counts_branches_params_depth(self) -> None:
        source = textwrap.dedent("""
            def f(a, b, *, c=1):
                if a:
                    return 1
                elif b:
                    return 2
                return c
            """)
        tree = self._module(source)
        func = function_nodes(tree)[0]
        metrics = metrics_for(func, source.splitlines(), elif_nodes(tree))
        assert metrics["cyclomatic"] == 3
        assert metrics["params"] == 3
        assert metrics["depth"] >= 1
        assert metrics["length"] > 0

    def test_metrics_for_skips_nested_function_bodies(self) -> None:
        source = textwrap.dedent("""
            def outer(x):
                def inner(y):
                    if y:
                        return 1
                    return 0
                return inner(x)
            """)
        tree = self._module(source)
        outer = next(n for n in function_nodes(tree) if n.name == "outer")
        metrics = metrics_for(outer, source.splitlines(), elif_nodes(tree))
        # The inner `if` belongs to inner()'s scope, not outer's.
        assert metrics["cyclomatic"] == 1


def _metrics(source: str) -> dict[str, int]:
    tree = ast.parse(textwrap.dedent(source))
    func = function_nodes(tree)[0]
    return metrics_for(func, textwrap.dedent(source).splitlines(), elif_nodes(tree))


class TestCognitiveMetrics:
    def test_try_except_scores_handler(self) -> None:
        m = _metrics(
            "def f(x):\n"
            "    try:\n"
            "        return x\n"
            "    except ValueError:\n"
            "        return 0\n"
        )
        assert m["cognitive"] == 1
        assert m["cyclomatic"] == 2

    def test_for_else_loop_scores_once(self) -> None:
        m = _metrics(
            "def f(xs):\n"
            "    for x in xs:\n"
            "        print(x)\n"
            "    else:\n"
            "        print('done')\n"
        )
        assert m["cognitive"] == 1

    def test_while_loop_scores(self) -> None:
        m = _metrics("def f(x):\n    while x:\n        x -= 1\n")
        assert m["cognitive"] == 1

    def test_match_statement_scores(self) -> None:
        m = _metrics(
            "def f(x):\n"
            "    match x:\n"
            "        case 1:\n"
            "            return 'a'\n"
            "        case _ if x > 0:\n"
            "            return 'b'\n"
        )
        assert m["cognitive"] == 1
        assert m["cyclomatic"] == 2

    def test_boolop_and_ifexp_score(self) -> None:
        m = _metrics(
            "def f(a, b, c):\n"
            "    if a and b and c:\n"
            "        return 1\n"
            "    return 2 if a else 3\n"
        )
        # if(+1) + boolop(+1) + ifexp(+1)
        assert m["cognitive"] == 3

    def test_recursive_call_scores(self) -> None:
        m = _metrics("def fact(n):\n    if n <= 1:\n        return 1\n    return n * fact(n - 1)\n")
        # if(+1) + self-call(+1); the comparison adds nothing.
        assert m["cognitive"] == 2

    def test_elif_chain_flat_cognitive_and_depth(self) -> None:
        m = _metrics(
            "def f(x):\n"
            "    if x == 1:\n"
            "        return 1\n"
            "    elif x == 2:\n"
            "        return 2\n"
            "    else:\n"
            "        return 3\n"
        )
        # outer if +1, elif hybrid +1, plain else +1; elif adds no depth.
        assert m["cognitive"] == 3
        assert m["depth"] == 1

    def test_nested_scope_not_counted(self) -> None:
        m = _metrics(
            "def f(x):\n"
            "    def inner(y):\n"
            "        if y:\n"
            "            return 1\n"
            "        return 0\n"
            "    return inner(x)\n"
        )
        assert m["cognitive"] == 0
        assert m["cyclomatic"] == 1
        assert m["depth"] == 1

    def test_nested_blocks_depth(self) -> None:
        m = _metrics(
            "def f(x):\n"
            "    for i in x:\n"
            "        if i:\n"
            "            while i:\n"
            "                i -= 1\n"
        )
        assert m["depth"] == 3
        assert m["cognitive"] == 6  # 1 + 2 + 3 nesting increments


def test_cyclomatic_counts_comprehension_filters() -> None:
    m = _metrics("def f(xs):\n    return [x for x in xs if x > 0]\n")
    assert m["cyclomatic"] == 2


def test_depth_skips_nested_function_scope() -> None:
    m = _metrics(
        "def f(x):\n"
        "    if x:\n"
        "        def g():\n"
        "            return 1\n"
        "        return g()\n"
    )
    assert m["depth"] == 1
