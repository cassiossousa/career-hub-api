"""Shared parser helpers: HTML stripping (no network)."""

from __future__ import annotations

from job_tracker_api.infrastructure.ingestion_parsers import (
    html_emphasis_terms,
    html_to_text,
)


def test_html_to_text_strips_scripts_and_scripts_tags() -> None:
    html = "<div>Hi<script>evil()</script><style>x{}</style><p>There</p></div>"
    text = html_to_text(html)
    assert "Hi" in text
    assert "There" in text
    assert "evil" not in text
    assert "x{}" not in text


def test_html_to_text_collapses_blank_lines() -> None:
    assert html_to_text("<p>a</p>\n\n\n<p>b</p>") == "a\nb"


class TestHtmlEmphasisTerms:
    def test_extracts_strong_and_b_in_document_order(self) -> None:
        html = "<p>We need <strong>Python</strong> and <b>FastAPI</b> daily.</p>"
        assert html_emphasis_terms(html) == ("Python", "FastAPI")

    def test_dedupes_case_insensitively(self) -> None:
        html = "<p><strong>Python</strong> ... <strong>python</strong></p>"
        assert html_emphasis_terms(html) == ("Python",)

    def test_ignores_script_style_and_short_spans(self) -> None:
        html = (
            "<style><strong>css</strong></style><script><b>js</b></script>"
            "<p><strong>x</strong><strong>A real requirement</strong></p>"
        )
        assert html_emphasis_terms(html) == ("A real requirement",)

    def test_empty_and_plain_html_yield_nothing(self) -> None:
        assert html_emphasis_terms("") == ()
        assert html_emphasis_terms("<p>no emphasis</p>") == ()

    def test_terms_capped_at_max_count(self) -> None:
        html = "".join(f"<p><strong>termo{i}</strong></p>" for i in range(25))
        assert len(html_emphasis_terms(html)) == 20
