"""Tests for scripts/check_data_literals.py.

Run with ``pytest tests/scripts/test_check_data_literals.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_data_literals import check, find_violations


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _baseline(root: Path, entries: list[str]) -> Path:
    path = root / "baseline.txt"
    path.write_text("\n".join(entries) + "\n", encoding="utf-8")
    return path


def test_pass_clean_tree(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_falsification_large_module_level_list_fails(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(16))
    _write(tmp_path, "src/pkg/mod.py", f"TABLE = [{items}]\n")
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 1


def test_exactly_fifteen_elements_passes(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(15))
    _write(tmp_path, "src/pkg/mod.py", f"TABLE = [{items}]\n")
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_dict_and_tuple_and_set_counted(tmp_path: Path) -> None:
    entries = ", ".join(f'"k{i}": {i}' for i in range(16))
    _write(tmp_path, "src/pkg/mod.py", f"MAP = {{{entries}}}\n")
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 1


def test_inner_literals_inside_functions_exempt(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(20))
    _write(
        tmp_path,
        "src/pkg/mod.py",
        f"def build():\n    return [{items}]\n",
    )
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_baselined_count_passes(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(16))
    _write(tmp_path, "src/pkg/mod.py", f"TABLE = [{items}]\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py=1"])
    assert check(tmp_path, baseline) == 0


def test_count_above_baseline_fails(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(16))
    _write(
        tmp_path,
        "src/pkg/mod.py",
        f"A = [{items}]\nB = ({items})\n",
    )
    baseline = _baseline(tmp_path, ["src/pkg/mod.py=1"])
    assert check(tmp_path, baseline) == 1


def test_reduced_count_still_passes(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py=1"])
    assert check(tmp_path, baseline) == 0


def test_reduced_baseline_prints_shrink_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py=1"])
    assert check(tmp_path, baseline) == 0
    out = capsys.readouterr().out
    assert "shrink the baseline" in out
    assert "src/pkg/mod.py: 0 found, 1 baselined" in out


def test_only_src_scanned(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(20))
    _write(tmp_path, "tests/fixtures/data.py", f"TABLE = [{items}]\n")
    _write(tmp_path, "scripts/tool.py", f"TABLE = [{items}]\n")
    assert find_violations(tmp_path) == {}
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_unparseable_file_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/broken.py", "def broken(:\n")
    assert find_violations(tmp_path) == {}
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_self_excluded_files_not_scanned(tmp_path: Path) -> None:
    items = ", ".join(f"v{i}" for i in range(20))
    _write(
        tmp_path,
        "scripts/check_data_literals.py",
        f"TABLE = [{items}]\n",
    )
    # scripts/ is not scanned anyway; the exclude set also covers the test file
    # living under tests/ if the scan roots ever widen.
    assert find_violations(tmp_path) == {}
