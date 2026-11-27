"""Unit tests for services/apply_llm.py — LLM answer drafting."""

from __future__ import annotations

import json

import pytest

from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
)
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun, ApplyRunStatus
from job_tracker_api.domain.llm import LlmError
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from job_tracker_api.domain.validation import ApplicationId, ApplyRunId, JobId
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from tests.support.fakes import FakeApplicationEventRepository, job
from tests.support.fakes.builders import NOW
from tests.support.fakes.llm import FakeLlmGateway


def _run() -> ApplyRun:
    return ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(9),
        job_id=JobId(7),
        status=ApplyRunStatus.INSPECTING,
        provider=ApplyProvider.GREENHOUSE,
        created_at=NOW,
        updated_at=NOW,
    )


def _fact(key: str, *, sensitivity: FactSensitivity = FactSensitivity.NORMAL) -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.PREFERENCES,
        value=f"{key}-value",
        sensitivity=sensitivity,
        created_at=NOW,
        updated_at=NOW,
    )


def _drafter(
    llm: FakeLlmGateway, events: FakeApplicationEventRepository, budget: int = 10_000
) -> ApplyAnswerDrafter:
    return ApplyAnswerDrafter(llm, events, model="fake-model", monthly_token_budget=budget)


def _exhaust_budget(
    monkeypatch: pytest.MonkeyPatch, events: FakeApplicationEventRepository
) -> None:
    """Seed spent tokens and align the budget window with fake timestamps."""
    from datetime import UTC, datetime

    import job_tracker_api.services.apply_llm as apply_llm

    monkeypatch.setattr(apply_llm, "_month_start", lambda: datetime(2025, 1, 1, tzinfo=UTC))
    events.add(
        ApplicationEventDraft(
            application_id=ApplicationId(1),
            kind=ApplicationEventKind.APPLY_LLM_DRAFT,
            payload={"tokens_in": 900, "tokens_out": 200},
        )
    )


class TestApplyAnswerDrafter:
    def test_drafts_free_text_and_records_event(self) -> None:
        llm = FakeLlmGateway(json.dumps({"answers": {"essay": "I love Acme's mission."}}))
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why do you want to work here?"),)
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        answer = answers["essay"]
        assert answer.source is ApplyAnswerSource.AI
        assert answer.value == "I love Acme's mission."
        assert answer.confidence < 1.0
        assert len(llm.calls) == 1
        event = events.events[-1]
        assert event.kind is ApplicationEventKind.APPLY_LLM_DRAFT
        assert event.payload["tokens_in"] == 120
        assert event.payload["tokens_out"] == 40
        assert event.payload["drafted"] == 1
        assert "I love Acme" not in json.dumps(event.payload)

    def test_no_candidates_skips_llm(self) -> None:
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        assert answers == {}
        assert llm.calls == []
        assert events.events == []

    def test_budget_exhausted_skips_call_and_audits(self, monkeypatch: pytest.MonkeyPatch) -> None:
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        _exhaust_budget(monkeypatch, events)
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = _drafter(llm, events, budget=1000).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        assert answers == {}
        assert llm.calls == []
        assert "budget" in str(events.events[-1].payload.get("error"))

    def test_llm_error_keeps_answers_and_audits(self) -> None:
        llm = FakeLlmGateway()
        llm.error = LlmError("provider down")
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        assert answers == {}
        assert events.events[-1].payload["error"] == "provider down"

    def test_malformed_completion_yields_no_drafts(self) -> None:
        llm = FakeLlmGateway("not json at all")
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        assert answers == {}
        assert events.events[-1].payload["drafted"] == 0

    def test_ignores_unknown_keys_and_non_string_values(self) -> None:
        llm = FakeLlmGateway(
            json.dumps(
                {
                    "answers": {
                        "essay": "Real answer",
                        "not_a_field": "hallucinated",
                        "essay2": 42,
                    }
                }
            )
        )
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers={}, facts=[]
        )
        assert set(answers) == {"essay"}

    def test_existing_answers_are_not_overwritten(self) -> None:
        llm = FakeLlmGateway(json.dumps({"answers": {"essay": "AI draft"}}))
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        existing = {"essay": ProposedAnswer("manual", ApplyAnswerSource.MANUAL, 1.0)}
        answers = _drafter(llm, events).draft(
            run=_run(), job=job(7), fields=fields, answers=existing, facts=[]
        )
        assert answers["essay"].source is ApplyAnswerSource.MANUAL
        assert llm.calls == []

    def test_pii_facts_excluded_from_prompt(self) -> None:
        llm = FakeLlmGateway("{}")
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        facts = [_fact("passport", sensitivity=FactSensitivity.PII)]
        _drafter(llm, events).draft(run=_run(), job=job(7), fields=fields, answers={}, facts=facts)
        assert "passport-value" not in str(llm.calls[0]["user"])


class TestDraftCoverLetter:
    def test_returns_letter_and_records_event(self) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "Dear Acme, I am excited."}))
        events = FakeApplicationEventRepository()
        letter = _drafter(llm, events).draft_cover_letter(
            run=_run(), job=job(7), facts=[], resume_excerpt="Ada — engineer"
        )
        assert letter == "Dear Acme, I am excited."
        assert len(llm.calls) == 1
        event = events.events[-1]
        assert event.payload["target"] == "cover_letter"
        assert event.payload["drafted"] == 1
        assert event.payload["tokens_in"] == 120

    def test_raw_prose_fallback(self) -> None:
        llm = FakeLlmGateway("Dear Acme,\n\nI am excited to apply.")
        events = FakeApplicationEventRepository()
        letter = _drafter(llm, events).draft_cover_letter(
            run=_run(), job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is not None
        assert letter.startswith("Dear Acme")

    def test_empty_letter_returns_none(self) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "   "}))
        events = FakeApplicationEventRepository()
        letter = _drafter(llm, events).draft_cover_letter(
            run=_run(), job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert events.events[-1].payload["drafted"] == 0

    def test_llm_error_returns_none_and_audits(self) -> None:
        llm = FakeLlmGateway()
        llm.error = LlmError("provider down")
        events = FakeApplicationEventRepository()
        letter = _drafter(llm, events).draft_cover_letter(
            run=_run(), job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert events.events[-1].payload["error"] == "provider down"
        assert events.events[-1].payload["target"] == "cover_letter"

    def test_budget_exhausted_returns_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        _exhaust_budget(monkeypatch, events)
        letter = _drafter(llm, events, budget=1000).draft_cover_letter(
            run=_run(), job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert llm.calls == []


class TestMaybeDraftCoverLetter:
    def _field(self) -> ApplyFormField:
        return ApplyFormField(key="cover", label="Cover letter", kind=ApplyFormFieldKind.FILE)

    def test_drafts_and_proposes_file_answer(self) -> None:
        llm = FakeLlmGateway(json.dumps({"letter": "Dear Acme"}))
        events = FakeApplicationEventRepository()
        answers: dict[str, ProposedAnswer] = {}
        letter = _drafter(llm, events).maybe_draft_cover_letter(
            run=_run(),
            job=job(7),
            fields=(self._field(),),
            answers=answers,
            facts=[],
            has_cover_letter=False,
            resume=None,
        )
        assert letter == "Dear Acme"
        assert answers["cover"].source is ApplyAnswerSource.AI
        assert answers["cover"].value == "cover_letter.txt"

    def test_skips_when_cover_letter_exists(self) -> None:
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        letter = _drafter(llm, events).maybe_draft_cover_letter(
            run=_run(),
            job=job(7),
            fields=(self._field(),),
            answers={},
            facts=[],
            has_cover_letter=True,
            resume=None,
        )
        assert letter is None
        assert llm.calls == []

    def test_skips_when_no_cover_letter_field(self) -> None:
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        letter = _drafter(llm, events).maybe_draft_cover_letter(
            run=_run(),
            job=job(7),
            fields=fields,
            answers={},
            facts=[],
            has_cover_letter=False,
            resume=None,
        )
        assert letter is None
        assert llm.calls == []
