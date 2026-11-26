"""Unit tests for apply-artifact renderers (resume/cover-letter text)."""

from __future__ import annotations

from job_tracker_api.domain.apply_artifacts import resume_to_text
from tests.support.fakes.builders import resume_content


class TestResumeToText:
    def test_renders_sections(self) -> None:
        content = resume_content()
        text = resume_to_text(content)
        assert "Cassio" in text
        assert "SUMMARY" in text
        assert "Tailored summary" in text
