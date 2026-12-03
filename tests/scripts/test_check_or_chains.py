"""Tests for scripts/check_or_chains.py.

Run with ``pytest tests/scripts/test_check_or_chains.py``.
"""

from __future__ import annotations

from pathlib import Path

from scripts.check_or_chains import check, find_violations


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_pass_clean_tree(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    assert check(tmp_path) == 0


def test_falsification_six_operand_or_fails(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "flag = a or b or c or d or e or f\n",
    )
    assert check(tmp_path) == 1


def test_exactly_five_operands_passes(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "flag = a or b or c or d or e\n",
    )
    assert check(tmp_path) == 0


def test_and_chain_not_flagged(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "flag = a and b and c and d and e and f and g\n",
    )
    assert check(tmp_path) == 0


def test_two_separate_three_operand_or_groups_pass(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "x = (a or b or c) and (d or e or f)\n",
    )
    assert check(tmp_path) == 0


def test_or_nested_inside_and_counted_per_chain(tmp_path: Path) -> None:
    # The inner 6-operand or is its own BoolOp node and must be flagged even
    # though it sits inside an `and` expression.
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "flag = ready and (a or b or c or d or e or f)\n",
    )
    assert check(tmp_path) == 1


def test_violation_line_reports_path_line_and_operand_count(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "x = 1\nflag = a or b or c or d or e or f\n",
    )
    assert find_violations(tmp_path) == ["src/pkg/mod.py:2 (6 operands)"]


def test_unparseable_file_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/broken.py", "def broken(:\n")
    assert check(tmp_path) == 0


def test_self_excluded_files_not_scanned(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "scripts/check_or_chains.py",
        "x = a or b or c or d or e or f\n",
    )
    assert find_violations(tmp_path) == []
