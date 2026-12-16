"""Tests for scripts/check_lint_suppressions.py.

Run with ``pytest tests/scripts/test_check_lint_suppressions.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_lint_suppressions import check, find_suppressions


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


def test_falsification_new_noqa_fails(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = open(url)  # noqa: S310\n")
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 1


def test_falsification_new_type_ignore_and_pylint_disable_fail(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "a = b  # type: ignore\n# pylint: disable=duplicate-code\n",
    )
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 1


def test_baselined_suppression_passes(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1  # noqa: S101\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py|noqa=1"])
    assert check(tmp_path, baseline) == 0


def test_added_suppression_beyond_baseline_fails(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        "x = 1  # noqa: S101\ny = 2  # noqa: S102\n",
    )
    baseline = _baseline(tmp_path, ["src/pkg/mod.py|noqa=1"])
    assert check(tmp_path, baseline) == 1


def test_reduced_count_still_passes(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py|noqa=2"])
    assert check(tmp_path, baseline) == 0


def test_reduced_baseline_prints_shrink_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, "src/pkg/mod.py", "x = 1  # noqa: S101\n")
    baseline = _baseline(tmp_path, ["src/pkg/mod.py|noqa=2"])
    assert check(tmp_path, baseline) == 0
    out = capsys.readouterr().out
    assert "shrink the baseline" in out
    assert "src/pkg/mod.py [noqa]: 1 found, 2 baselined" in out


def test_suppression_inside_string_literal_not_counted(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "src/pkg/mod.py",
        'DOC = "use # noqa to silence bandit"\n',
    )
    assert find_suppressions(tmp_path) == {}
    baseline = _baseline(tmp_path, [])
    assert check(tmp_path, baseline) == 0


def test_self_excluded_files_not_scanned(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "scripts/check_lint_suppressions.py",
        '# """Gate docstring mentioning # noqa patterns."""\n',
    )
    assert "scripts/check_lint_suppressions.py" not in {
        rel for rel, _ in find_suppressions(tmp_path)
    }
