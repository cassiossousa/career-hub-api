"""Domain invariant tests: validation primitives (cleaning, locale, enums)."""

from __future__ import annotations

from types import MappingProxyType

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


class TestValidationEdges:
    def test_clean_locale_field_name_in_message(self) -> None:
        with pytest.raises(val.DomainValidationError, match="labels must match"):
            val.clean_locale("EN", field="labels")
        assert val.clean_locale(" en ") == "en"

    def test_clean_tags_exact_output_and_bounds(self) -> None:
        assert val.clean_tags(("b", "a", "B", "a")) == ("a", "b")
        with pytest.raises(val.DomainValidationError):
            val.clean_tags(["a b"])
        with pytest.raises(val.DomainValidationError):
            val.clean_tags(["x" * (val.TAG_MAX_LENGTH + 1)])
        assert val.clean_tags(["x" * val.TAG_MAX_LENGTH]) == ("x" * val.TAG_MAX_LENGTH,)
        with pytest.raises(val.DomainValidationError):
            val.clean_tags([f"t{i}" for i in range(val.TAG_MAX_COUNT + 1)])
        ok = val.clean_tags([f"t{i}" for i in range(val.TAG_MAX_COUNT)])
        assert len(ok) == val.TAG_MAX_COUNT

    def test_clean_skill_group_name_bounds_and_pattern(self) -> None:
        with pytest.raises(val.DomainValidationError):
            val.clean_skill_group_name("has space")
        with pytest.raises(val.DomainValidationError):
            val.clean_skill_group_name("x" * (val.SKILL_GROUP_NAME_MAX_LENGTH + 1))
        assert val.clean_skill_group_name("My-Group") == "my-group"

    def test_clean_form_field_texts_bounds_and_order(self) -> None:
        assert val.clean_form_field_texts(" key ", " label ") == ("key", "label")
        with pytest.raises(val.DomainValidationError):
            val.clean_form_field_texts("k" * 201, "l")
        with pytest.raises(val.DomainValidationError):
            val.clean_form_field_texts("k", "l" * 301)
        ok = val.clean_form_field_texts("k" * 200, "l" * 300)
        assert ok == ("k" * 200, "l" * 300)

    def test_clean_labels_edges(self) -> None:
        assert isinstance(val.clean_labels(None), MappingProxyType)
        cleaned = val.clean_labels({"en": "  Hello  ", "pt-BR": "   "})
        assert dict(cleaned) == {"en": "Hello"}
        with pytest.raises(val.DomainValidationError):
            val.clean_labels({"EN": "x"})
        with pytest.raises(val.DomainValidationError):
            val.clean_labels({"en": "x" * 101})
        with pytest.raises(val.DomainValidationError):
            val.clean_labels(
                {
                    f"{chr(97 + i // 26)}{chr(97 + i % 26)}": "x"
                    for i in range(val.MAX_SKILL_LABEL_LOCALES + 1)
                }
            )

    def test_clean_labels_boundaries_and_normalization(self) -> None:
        max_locales = {
            f"{chr(97 + i // 26)}{chr(97 + i % 26)}": "x"
            for i in range(val.MAX_SKILL_LABEL_LOCALES)
        }
        assert len(val.clean_labels(max_locales)) == val.MAX_SKILL_LABEL_LOCALES
        assert val.clean_labels({"en": "x" * val.SKILL_LABEL_MAX_LENGTH}) == {
            "en": "x" * val.SKILL_LABEL_MAX_LENGTH
        }

        result = val.clean_labels({"en": "x"})
        assert isinstance(result, MappingProxyType)

        # Locale keys are cleaned like values; NULs are stripped everywhere.
        assert dict(val.clean_labels({" en ": "Hi\x00 there ", "pt-BR": "Oi"})) == {
            "en": "Hi there",
            "pt-BR": "Oi",
        }
        # Keys colliding after cleaning: last write wins, count stays bounded.
        assert dict(val.clean_labels({"en": "first", " en ": "second"})) == {"en": "second"}

    def test_as_mapping_and_as_opt_int(self) -> None:
        assert val.as_mapping({"a": 1}) == {"a": 1}
        bad_values: list[object] = [[], "x", 5]
        for bad in bad_values:
            with pytest.raises(val.DomainValidationError, match="expected an object"):
                val.as_mapping(bad)
        assert val.as_opt_int(None) is None
        assert val.as_opt_int(7) == 7
        assert val.as_opt_int("42") == 42
        with pytest.raises(val.DomainValidationError, match="expected an integer"):
            val.as_opt_int(True)
        with pytest.raises(ValueError, match="invalid literal"):
            val.as_opt_int("not-a-number")

    def test_validate_month_edges(self) -> None:
        assert val.validate_month("2020-01", field_name="start") == "2020-01"
        assert val.validate_month("2020-12", field_name="start") == "2020-12"
        for bad in ("2020-00", "2020-13", "2020-1", "20-01", "202001"):
            with pytest.raises(val.DomainValidationError, match="YYYY-MM"):
                val.validate_month(bad, field_name="start")
