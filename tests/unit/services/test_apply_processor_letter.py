"""Template cover-letter fallback tests (split from test_apply_processor)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    AtsInspection,
)
from job_tracker_api.domain.cover_letters import CoverLetterDraft
from job_tracker_api.domain.llm import LlmError
from tests.support.fakes.llm import FakeLlmGateway

if TYPE_CHECKING:
    from .apply_harness import ApplyHarness


def _cover_inspection() -> AtsInspection:
    return AtsInspection(
        fields=(
            ApplyFormField(key="email", label="Email", required=True),
            ApplyFormField(key="cover", label="Cover letter", kind=ApplyFormFieldKind.FILE),
        )
    )


class TestCoverLetterTemplateFallback:
    """No LLM (or LLM failure) still yields a reviewable cover letter."""

    def test_template_letter_without_drafter(self, harness: ApplyHarness) -> None:
        harness.ats.inspection = _cover_inspection()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        answer = run.proposed_answers["cover"]
        assert answer.source is ApplyAnswerSource.TEMPLATE
        assert answer.value == "cover_letter.txt"
        preview = run.artifacts["cover_letter.txt"]
        assert isinstance(preview, dict)
        assert "position at Acme" in preview["text"]
        assert "Cassio" in preview["text"]

    def test_template_letter_when_llm_fails(self, harness: ApplyHarness) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "AI letter"}))
        llm.error = LlmError("gateway down")
        harness.attach_drafter(llm)
        harness.ats.inspection = _cover_inspection()
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        answer = run.proposed_answers["cover"]
        assert answer.source is ApplyAnswerSource.TEMPLATE
        preview = run.artifacts["cover_letter.txt"]
        assert isinstance(preview, dict)
        assert "position at Acme" in preview["text"]
        assert llm.calls != []

    def test_persisted_cover_letter_beats_template(self, harness: ApplyHarness) -> None:
        app_id = harness.application()
        harness.letters.upsert(
            CoverLetterDraft(application_id=app_id, locale="en", body_text="Stored letter")
        )
        harness.ats.inspection = _cover_inspection()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        answer = run.proposed_answers["cover"]
        assert answer.source is ApplyAnswerSource.COVER_LETTER
        preview = run.artifacts["cover_letter.txt"]
        assert isinstance(preview, dict)
        assert preview["text"] == "Stored letter"

    def test_no_cover_field_no_letter_artifact(self, harness: ApplyHarness) -> None:
        run = harness.inspected()
        assert "cover_letter.txt" not in run.artifacts

    def test_unrelated_file_field_gets_no_letter_artifact(self, harness: ApplyHarness) -> None:
        harness.ats.inspection = AtsInspection(
            fields=(
                ApplyFormField(
                    key="transcript",
                    label="Upload transcript",
                    kind=ApplyFormFieldKind.FILE,
                ),
            )
        )
        app_id = harness.application()
        harness.service.enqueue(app_id)
        run = harness.processor.inspect_next()
        assert run is not None
        assert "transcript" not in run.proposed_answers
        assert "cover_letter.txt" not in run.artifacts
