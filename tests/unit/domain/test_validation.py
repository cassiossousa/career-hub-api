"""Domain invariant tests: validation primitives (cleaning, locale, enums)."""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from job_tracker_api.domain import validation as val

MAX_EXAMPLES = 50

# A valid tag slug per val.TAG_PATTERN, bounded by val.TAG_MAX_LENGTH.
_slug = st.from_regex(r"[a-z0-9]+(?:-[a-z0-9]+)*", fullmatch=True).filter(
    lambda s: len(s) <= val.TAG_MAX_LENGTH
)
_text = st.text(max_size=200)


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


# --- Property tests (hypothesis): invariants over generated inputs ---
# Example-based tests pin specific cases; these assert sortedness/dedup of
# tags, NUL stripping, blank handling, and locale shape (ADR 0025).


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(st.lists(_slug, max_size=val.TAG_MAX_COUNT))
def test_clean_tags_valid_slugs_are_sorted_deduplicated(slugs: list[str]) -> None:
    result = val.clean_tags(slugs)
    assert result == tuple(sorted(set(result)))
    assert all(val.TAG_PATTERN.match(tag) for tag in result)
    assert len(result) <= val.TAG_MAX_COUNT


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(st.lists(_slug, max_size=val.TAG_MAX_COUNT))
def test_clean_tags_is_idempotent(slugs: list[str]) -> None:
    once = val.clean_tags(slugs)
    assert val.clean_tags(once) == once


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(_slug, _slug)
def test_clean_tags_dedups_across_case_and_whitespace(a: str, b: str) -> None:
    result = val.clean_tags([f"  {a.upper()}\x00 ", f"\t{b}\n"])
    assert "\x00" not in "".join(result)
    assert result == tuple(sorted(set(result)))


def test_clean_tags_none_and_blanks() -> None:
    assert val.clean_tags(None) == ()
    assert val.clean_tags(["", "   ", "\x00"]) == ()


@settings(max_examples=MAX_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_text)
def test_clean_text_output_is_clean(raw: str) -> None:
    try:
        result = val.clean_text(raw, field="f", max_length=100)
    except val.DomainValidationError:
        return
    assert "\x00" not in result
    assert result == result.strip()
    assert len(result) <= 100
    assert result != ""


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(st.one_of(st.none(), _text))
def test_clean_optional_text_blank_becomes_none(raw: str | None) -> None:
    result = val.clean_optional_text(raw, field="f", max_length=100)
    if result is not None:
        assert "\x00" not in result
        assert result == result.strip()
        assert result != ""


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(st.one_of(st.none(), _text))
def test_clean_optional_text_is_idempotent(raw: str | None) -> None:
    once = val.clean_optional_text(raw, field="f", max_length=100)
    if once is None:
        assert val.clean_optional_text(None, field="f", max_length=100) is None
        return
    assert val.clean_optional_text(once, field="f", max_length=100) == once


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(
    st.tuples(
        st.from_regex(r"[a-z]{2}", fullmatch=True),
        st.one_of(st.none(), st.from_regex(r"[A-Za-z]{2}", fullmatch=True)),
    )
)
def test_clean_locale_accepts_bcp47_shapes(parts: tuple[str, str | None]) -> None:
    lang, region = parts
    value = lang if region is None else f"{lang}-{region}"
    result = val.clean_locale(value)
    assert val.LOCALE_PATTERN.match(result)
    assert result == value


@settings(max_examples=MAX_EXAMPLES, deadline=None)
@given(st.text(alphabet=st.characters(blacklist_categories=("Lu", "Ll", "Lo")), max_size=20))
def test_clean_locale_rejects_non_alpha(raw: str) -> None:
    # Digits/symbols can never form a valid locale tag.
    with pytest.raises(val.DomainValidationError):
        val.clean_locale(raw)
