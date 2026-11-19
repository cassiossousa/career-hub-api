"""Domain invariant tests: validation primitives (cleaning, locale, enums)."""

from __future__ import annotations

import pytest

from job_tracker_api.domain import validation as val


class TestValidation:
    def test_clean_text_strips_and_rejects_empty(self) -> None:
        assert val.clean_text("  hi  ", field="f", max_length=10) == "hi"
        with pytest.raises(val.DomainValidationError):
            val.clean_text("   ", field="f", max_length=10)
        with pytest.raises(val.DomainValidationError):
            val.clean_text("x" * 11, field="f", max_length=10)

    def test_clean_text_strips_nul_bytes(self) -> None:
        # Postgres text/jsonb cannot store \x00; boundary cleaning drops it.
        assert val.clean_text("a\x00b", field="f", max_length=10) == "ab"
        assert val.clean_optional_text("a\x00b", field="f", max_length=10) == "ab"
        with pytest.raises(val.DomainValidationError):
            val.clean_text("\x00", field="f", max_length=10)
        assert val.clean_optional_text("\x00", field="f", max_length=10) is None

    def test_clean_optional_text_blank_to_none(self) -> None:
        assert val.clean_optional_text(None, field="f", max_length=5) is None
        assert val.clean_optional_text("  ", field="f", max_length=5) is None
        assert val.clean_optional_text(" hi ", field="f", max_length=5) == "hi"
        with pytest.raises(val.DomainValidationError):
            val.clean_optional_text("x" * 6, field="f", max_length=5)

    def test_clean_locale_validates_pattern(self) -> None:
        assert val.clean_locale("en") == "en"
        assert val.clean_locale(" pt-BR ") == "pt-BR"
        for bad in ("", "EN", "english", "en-US-x", "x" * 17):
            with pytest.raises(val.DomainValidationError):
                val.clean_locale(bad)
