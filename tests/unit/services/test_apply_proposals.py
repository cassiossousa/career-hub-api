"""Unit tests for proposal helpers (services/apply_proposals)."""

from __future__ import annotations

from datetime import UTC, datetime

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.cover_letters import CoverLetter
from job_tracker_api.domain.resumes import ResumeContent
from job_tracker_api.domain.validation import ApplicationId, CoverLetterId
from job_tracker_api.services.apply_proposals import (
    ProposalInputs,
    TemplateLetterRequest,
    artifact_previews,
    template_cover_letter,
    template_letter,
)
from tests.support.fakes.builders import job, portfolio_basics

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _cover_field() -> ApplyFormField:
    return ApplyFormField(key="cover_letter", label="Cover letter", kind=ApplyFormFieldKind.FILE)


def _request(
    fields: tuple[ApplyFormField, ...],
    answers: dict[str, ProposedAnswer] | None = None,
) -> TemplateLetterRequest:
    return TemplateLetterRequest(
        job=job(),
        fields=fields,
        answers={} if answers is None else answers,
        resume_content=None,
        basics=portfolio_basics(),
    )


class TestTemplateCoverLetter:
    def test_returns_none_without_cover_upload_field(self) -> None:
        answers: dict[str, ProposedAnswer] = {}
        letter = template_cover_letter(
            _request((ApplyFormField(key="email", label="Email"),), answers)
        )
        assert letter is None
        assert answers == {}

    def test_returns_none_when_field_already_answered(self) -> None:
        answers = {"cover_letter": ProposedAnswer("mine.txt", ApplyAnswerSource.MANUAL)}
        letter = template_cover_letter(_request((_cover_field(),), answers))
        assert letter is None
        assert answers["cover_letter"].value == "mine.txt"

    def test_generates_letter_and_proposes_upload(self) -> None:
        answers: dict[str, ProposedAnswer] = {}
        letter = template_cover_letter(_request((_cover_field(),), answers))
        assert letter is not None
        assert "Acme" in letter
        proposed = answers["cover_letter"]
        assert proposed.value == "cover_letter.txt"
        assert proposed.source is ApplyAnswerSource.TEMPLATE


class TestTemplateLetter:
    def test_delegates_to_template_cover_letter(self) -> None:
        docs = ProposalInputs(facts=(), resume=None, cover_letter=None, basics=portfolio_basics())
        letter = template_letter(job(), (_cover_field(),), {}, docs)
        assert letter is not None
        assert "Acme" in letter

    def test_returns_none_without_cover_field(self) -> None:
        docs = ProposalInputs(facts=(), resume=None, cover_letter=None, basics=portfolio_basics())
        assert template_letter(job(), (), {}, docs) is None


class TestArtifactPreviews:
    def test_empty_when_no_artifacts(self) -> None:
        assert artifact_previews(None, None) == {}

    def test_resume_and_cover_letter_become_text_previews(self) -> None:
        resume = ResumeContent(locale="en", summary="Summary", basics=portfolio_basics())
        letter = CoverLetter(
            id=CoverLetterId(1),
            application_id=ApplicationId(1),
            locale="en",
            subject=None,
            body_text="Dear hiring team",
            created_at=NOW,
            updated_at=NOW,
        )
        previews = artifact_previews(resume, letter)
        assert set(previews) == {"resume.txt", "cover_letter.txt"}
        assert previews["cover_letter.txt"]["text"] == "Dear hiring team"
        assert previews["cover_letter.txt"]["contentType"]
        assert "Summary" in previews["resume.txt"]["text"]
