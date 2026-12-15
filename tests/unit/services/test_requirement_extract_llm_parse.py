"""Strict-parse coverage for the LLM requirement payload module."""

from __future__ import annotations

from job_tracker_api.domain.requirement_emphasis import KEY_TERM_WEIGHT
from job_tracker_api.services.requirement_extract_llm_parse import _parse_requirements


def test_parse_required_and_preferred_weights() -> None:
    reqs = _parse_requirements(
        '{"required": ["Python 3.11+", "FastAPI"], "preferred": ["Kubernetes"]}'
    )
    assert reqs is not None
    assert [(r.text, r.weight) for r in reqs] == [
        ("Python 3.11+", 7),
        ("FastAPI", 7),
        ("Kubernetes", 3),
    ]


def test_parse_key_terms_get_key_term_weight() -> None:
    reqs = _parse_requirements(
        '{"required": ["Go"], "preferred": [], "key_terms": ["Kubernetes", "Terraform"]}'
    )
    assert reqs is not None
    assert [(r.text, r.weight) for r in reqs] == [
        ("Go", 7),
        ("Kubernetes", KEY_TERM_WEIGHT),
        ("Terraform", KEY_TERM_WEIGHT),
    ]


def test_parse_dedupes_terms_across_lists() -> None:
    reqs = _parse_requirements(
        '{"required": ["Go"], "preferred": ["Kubernetes"], "key_terms": ["go", "kubernetes"]}'
    )
    assert reqs is not None
    assert [r.text for r in reqs] == ["Go", "Kubernetes"]


def test_parse_dedupes_within_single_list() -> None:
    reqs = _parse_requirements('{"required": ["Go", "  go  ", "GO"]}')
    assert reqs is not None
    assert [r.text for r in reqs] == ["Go"]


def test_parse_rejects_non_json_and_missing_lists() -> None:
    assert _parse_requirements("no json here") is None
    assert _parse_requirements('{"required": "not a list"}') == ()
    assert _parse_requirements("[]") is None


def test_parse_skips_non_string_items() -> None:
    reqs = _parse_requirements('{"required": ["Go", 42, null]}')
    assert reqs is not None
    assert [r.text for r in reqs] == ["Go"]


def test_parse_strips_code_fence() -> None:
    reqs = _parse_requirements('```json\n{"required": ["Go"]}\n```')
    assert reqs is not None
    assert [r.text for r in reqs] == ["Go"]


def test_parse_rejects_malformed_json_inside_braces() -> None:
    assert _parse_requirements('{"required": [}') is None
