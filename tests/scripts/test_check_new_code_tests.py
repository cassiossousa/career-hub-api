"""Tests for scripts/check_new_code_tests.py — target/mapping/assertion logic."""

from __future__ import annotations

import argparse
import subprocess
import textwrap
from pathlib import Path

import pytest

from scripts import check_gate_lib as gate_lib
from scripts import check_new_code_tests as gate


def _write(root: Path, rel: str, source: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


class TestIsTarget:
    def test_src_module_is_target(self) -> None:
        assert gate.is_target("src/job_tracker_api/domain/jobs.py") is True

    def test_script_is_target(self) -> None:
        assert gate.is_target("scripts/verify_all.py") is True
        assert gate.is_target("scripts/nested/deep.py") is True

    def test_exempt_paths_are_not_targets(self) -> None:
        for rel in (
            "tests/unit/domain/test_jobs.py",
            "alembic/versions/0001_x.py",
            "docs/guide.md",
            ".agents/context/0001-x.md",
            ".github/workflows/ci.yml",
            "README.md",
            "openapi.json",
            "uv.lock",
            "pyproject.toml",
            ".semgrep.yml",
            ".gitignore",
            "src/job_tracker_api/domain/jobs.txt",
            "src/job_tracker_api/domain/jobs.md",
            "tools/helper.py",
        ):
            assert gate.is_target(rel) is False, rel

    @pytest.mark.parametrize(
        ("rel", "source"),
        [
            (
                "src/job_tracker_api/api/schemas/__init__.py",
                (
                    '"""Barrel."""\n\nfrom job_tracker_api.api.schemas.jobs import JobCreate\n\n'
                    '__all__ = ["JobCreate"]\n'
                ),
            ),
            ("src/job_tracker_api/domain/__init__.py", "def register() -> None:\n    pass\n"),
            ("src/job_tracker_api/api/routes/__init__.py", "class X:\n    pass\n"),
        ],
    )
    def test_init_barrel_exempt_logic_is_target(
        self, tmp_path: Path, rel: str, source: str
    ) -> None:
        _write(tmp_path, rel, source)
        is_barrel = rel.endswith("api/schemas/__init__.py")
        assert gate.is_target(rel, root=tmp_path) is not is_barrel

    def test_unparseable_init_fails_safe(self, tmp_path: Path) -> None:
        rel = "src/job_tracker_api/bad/__init__.py"
        _write(tmp_path, rel, "def broken(:\n")
        assert gate.is_target(rel, root=tmp_path) is True

    def test_scripts_init_has_no_barrel_exemption(self, tmp_path: Path) -> None:
        _write(tmp_path, "scripts/__init__.py", '"""pkg."""\n')
        assert gate.is_target("scripts/__init__.py", root=tmp_path) is True


class TestSrcTestTokens:
    def test_plain_stem(self) -> None:
        assert gate.src_test_tokens("src/job_tracker_api/domain/applications.py") == {
            "applications"
        }

    def test_init_uses_parent_dir(self) -> None:
        assert gate.src_test_tokens("src/job_tracker_api/api/routes/__init__.py") == {
            "__init__",
            "routes",
        }

    def test_short_stem_uses_parent_dir(self) -> None:
        assert gate.src_test_tokens("src/job_tracker_api/domain/llm.py") == {"llm", "domain"}


class TestMappedTestCandidates:
    def test_scripts_exact_basename(self) -> None:
        changed = {
            "scripts/foo.py",
            "tests/scripts/test_foo.py",
            "tests/unit/test_foo.py",
        }
        assert gate.mapped_test_candidates("scripts/foo.py", changed) == [
            "tests/scripts/test_foo.py"
        ]

    def test_scripts_test_must_be_in_diff(self) -> None:
        assert gate.mapped_test_candidates("scripts/foo.py", {"scripts/foo.py"}) == []

    def test_src_substring_match(self) -> None:
        changed = {
            "src/job_tracker_api/domain/applications.py",
            "tests/unit/domain/test_applications.py",
            "tests/unit/services/test_jobs.py",
        }
        assert gate.mapped_test_candidates(
            "src/job_tracker_api/domain/applications.py", changed
        ) == ["tests/unit/domain/test_applications.py"]

    def test_src_token_must_match(self) -> None:
        changed = {
            "src/job_tracker_api/domain/jobs.py",
            "tests/unit/domain/test_applications.py",
        }
        assert gate.mapped_test_candidates("src/job_tracker_api/domain/jobs.py", changed) == []


class TestRealAssertions:
    @pytest.mark.parametrize(
        "source",
        [
            "def test_x():\n    assert 1 == 1\n",
            (
                "import pytest\n\ndef test_x():\n"
                "    with pytest.raises(ValueError):\n        raise ValueError\n"
            ),
            "import pytest\n\ndef test_x():\n    pytest.fail('nope')\n",
            "class TestX:\n    def test_x(self):\n        self.fail('nope')\n",
            "async def test_x():\n    assert True\n",
        ],
    )
    def test_real_tests_count(self, tmp_path: Path, source: str) -> None:
        assert gate.test_file_has_real_assertions(_write(tmp_path, "test_x.py", source))

    @pytest.mark.parametrize(
        "source",
        [
            "def test_x():\n    pass\n",
            "def helper():\n    assert True\n\ndef test_x():\n    pass\n",
            "def test_x():\n    pytest.skip('later')\n",
        ],
    )
    def test_stubs_do_not_count(self, tmp_path: Path, source: str) -> None:
        assert not gate.test_file_has_real_assertions(_write(tmp_path, "test_x.py", source))


class TestStagedFiles:
    def test_returns_cached_diff_paths(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: list[tuple[str, ...]] = []

        def fake_git(*args: str) -> str:
            seen.append(args)
            return "scripts/x.py\nsrc/job_tracker_api/domain/jobs.py\n"

        monkeypatch.setattr(gate, "_git", fake_git)
        assert gate.staged_files() == {
            "scripts/x.py",
            "src/job_tracker_api/domain/jobs.py",
        }
        assert seen == [("diff", "--cached", "--name-only", "--diff-filter=ACMR")]


class TestCollectChanged:
    @staticmethod
    def _args(**overrides: object) -> argparse.Namespace:
        values: dict[str, object] = {"base": None, "staged": False, "allowlist": ""}
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_staged_returns_cached_files(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate, "staged_files", lambda: {"scripts/x.py"})
        changed, code = gate.collect_changed(self._args(staged=True))
        assert changed == {"scripts/x.py"}
        assert code == 0

    def test_no_base_ref_skips_with_zero(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gate, "_merge_base", lambda: None)
        changed, code = gate.collect_changed(self._args())
        assert changed is None
        assert code == 0

    def test_git_failure_returns_one(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def boom(*args: str) -> set[str]:
            raise subprocess.CalledProcessError(1, args)

        monkeypatch.setattr(gate, "staged_files", boom)
        changed, code = gate.collect_changed(self._args(staged=True))
        assert changed is None
        assert code == 1


class TestGitHelperDelegation:
    def test_helpers_delegate_to_shared_gate_lib(self) -> None:
        # The clone-detection gate rejects private copies of the shared
        # git plumbing; these aliases must stay bound to check_gate_lib.
        assert vars(gate)["_git"] is gate_lib.git
        assert vars(gate)["_merge_base"] is gate_lib.merge_base
        assert vars(gate)["_split_paths"] is gate_lib.split_paths


class TestAllowlistCovers:
    def test_exact_path_match(self) -> None:
        assert gate.allowlist_covers("scripts/x.py", "scripts/x.py")

    def test_prefix_match_requires_trailing_slash(self) -> None:
        assert gate.allowlist_covers(
            "src/job_tracker_api/api/", "src/job_tracker_api/api/routes/jobs.py"
        )
        assert not gate.allowlist_covers(
            "src/job_tracker_api/api", "src/job_tracker_api/api/routes/jobs.py"
        )

    def test_unrelated_path_not_covered(self) -> None:
        assert not gate.allowlist_covers("scripts/x.py", "scripts/y.py")
        assert not gate.allowlist_covers("scripts/", "alembic/env.py")


def test_unparseable_test_file_has_no_real_assertions(tmp_path: Path) -> None:
    bad = tmp_path / "test_broken.py"
    bad.write_text("def test_x(:\n", encoding="utf-8")
    assert gate.test_file_has_real_assertions(bad) is False
