"""Sanity tests for the shared requirement-section heading lexicon."""

from __future__ import annotations

from job_tracker_api.domain.requirement_lexicon import (
    _EXCLUDED_HEADINGS,
    _LEGAL_HEADINGS,
    _NICE_HEADINGS,
    _REQUIRED_HEADINGS,
)


def test_all_heading_sets_are_frozensets_of_lowercase_strings() -> None:
    for headings in (
        _REQUIRED_HEADINGS,
        _NICE_HEADINGS,
        _LEGAL_HEADINGS,
        _EXCLUDED_HEADINGS,
    ):
        assert isinstance(headings, frozenset)
        assert headings
        assert all(isinstance(h, str) and h == h.lower() and h.strip() for h in headings)


def test_required_and_nice_headings_are_disjoint() -> None:
    assert _REQUIRED_HEADINGS.isdisjoint(_NICE_HEADINGS)


def test_excluded_covers_legal_and_company_sections() -> None:
    assert _LEGAL_HEADINGS <= _EXCLUDED_HEADINGS
    assert "responsabilidades" in _EXCLUDED_HEADINGS
    assert "beneficios" in _EXCLUDED_HEADINGS


def test_canonical_headings_present() -> None:
    assert "requirements" in _REQUIRED_HEADINGS
    assert "requisitos" in _REQUIRED_HEADINGS
    assert "nice to have" in _NICE_HEADINGS
    assert "equal opportunity" in _LEGAL_HEADINGS
