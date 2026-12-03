"""Shared parser helpers: HTML stripping (no network)."""

from __future__ import annotations

from job_tracker_api.infrastructure.ingestion_parsers import html_to_text


def test_html_to_text_strips_scripts_and_scripts_tags() -> None:
    html = "<div>Hi<script>evil()</script><style>x{}</style><p>There</p></div>"
    text = html_to_text(html)
    assert "Hi" in text
    assert "There" in text
    assert "evil" not in text
    assert "x{}" not in text


def test_html_to_text_collapses_blank_lines() -> None:
    assert html_to_text("<p>a</p>\n\n\n<p>b</p>") == "a\nb"
