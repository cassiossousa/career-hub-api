"""Unit tests for shared repository helpers (``_common``)."""

from __future__ import annotations

from job_tracker_api.infrastructure.repositories._common import escape_like


class TestEscapeLike:
    def test_plain_value_unchanged(self) -> None:
        assert escape_like("python") == "python"

    def test_percent_and_underscore_escaped(self) -> None:
        assert escape_like("100%_off") == "100\\%\\_off"

    def test_backslash_escaped_first(self) -> None:
        assert escape_like("a\\b") == "a\\\\b"

    def test_combined_metacharacters(self) -> None:
        assert escape_like("\\%_") == "\\\\\\%\\_"
