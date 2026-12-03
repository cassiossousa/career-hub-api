"""Unit tests for ApplyCoverLetterDrafter.redraft — answer replacement rules."""

from __future__ import annotations

import json

from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.llm import LlmError
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from tests.support.fakes import FakeApplicationEventRepository
from tests.support.fakes.llm import FakeLlmGateway

from .apply_llm_helpers import _redraft


class TestRedraft:
    def test_replaces_ai_answers_and_preserves_others(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "Fresh draft", "notes": "Also fresh"}})
        fields = (
            ApplyFormField(key="essay", label="Why us?"),
            ApplyFormField(key="notes", label="Anything else?"),
            ApplyFormField(key="email", label="Email"),
        )
        answers = {
            "essay": ProposedAnswer("Stale draft", ApplyAnswerSource.AI, 0.6),
            "email": ProposedAnswer("me@x.com", ApplyAnswerSource.MANUAL, 1.0),
        }
        result = _redraft(llm_drafter, llm_run, (fields, answers))
        assert result["essay"].value == "Fresh draft"
        assert result["essay"].source is ApplyAnswerSource.AI
        assert result["notes"].value == "Also fresh"
        assert result["email"].source is ApplyAnswerSource.MANUAL
        assert len(fake_llm.calls) == 1

    def test_omitted_fields_lose_their_ai_draft(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "Only this"}})
        fields = (
            ApplyFormField(key="essay", label="Why us?"),
            ApplyFormField(key="notes", label="Anything else?"),
        )
        answers = {
            "essay": ProposedAnswer("Old", ApplyAnswerSource.AI, 0.6),
            "notes": ProposedAnswer("Old notes", ApplyAnswerSource.AI, 0.6),
        }
        result = _redraft(llm_drafter, llm_run, (fields, answers))
        assert result["essay"].value == "Only this"
        assert "notes" not in result

    def test_llm_failure_returns_answers_unchanged(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.error = LlmError("provider down")
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = {"essay": ProposedAnswer("Keep me", ApplyAnswerSource.AI, 0.6)}
        result = _redraft(llm_drafter, llm_run, (fields, answers))
        assert result == answers
        assert llm_events.events[-1].payload["error"] == "provider down"

    def test_no_redraftable_fields_skips_llm(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fields = (ApplyFormField(key="email", label="Email"),)
        answers = {"email": ProposedAnswer("me@x.com", ApplyAnswerSource.MANUAL, 1.0)}
        result = _redraft(llm_drafter, llm_run, (fields, answers))
        assert result == answers
        assert fake_llm.calls == []
        assert llm_events.events == []

    def test_field_key_limits_redraft_to_one_field(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "Fresh"}})
        fields = (
            ApplyFormField(key="essay", label="Why us?"),
            ApplyFormField(key="notes", label="Anything else?"),
        )
        answers = {
            "essay": ProposedAnswer("Old", ApplyAnswerSource.AI, 0.6),
            "notes": ProposedAnswer("Old notes", ApplyAnswerSource.AI, 0.6),
        }
        result = _redraft(llm_drafter, llm_run, (fields, answers), field_key="essay")
        assert result["essay"].value == "Fresh"
        assert result["notes"].value == "Old notes"

    def test_unknown_field_key_skips_llm(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = {"essay": ProposedAnswer("Keep", ApplyAnswerSource.AI, 0.6)}
        result = _redraft(llm_drafter, llm_run, (fields, answers), field_key="missing")
        assert result == answers
        assert fake_llm.calls == []
        assert llm_events.events == []

    def test_ai_file_answer_is_preserved(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "Draft"}})
        fields = (
            ApplyFormField(key="essay", label="Why us?"),
            ApplyFormField(key="cv", label="Resume", kind=ApplyFormFieldKind.FILE),
        )
        answers = {
            "essay": ProposedAnswer("Old", ApplyAnswerSource.AI, 0.6),
            "cv": ProposedAnswer("resume.txt", ApplyAnswerSource.AI, 0.6),
        }
        result = _redraft(llm_drafter, llm_run, (fields, answers))
        assert result["cv"].value == "resume.txt"
        assert result["essay"].value == "Draft"
