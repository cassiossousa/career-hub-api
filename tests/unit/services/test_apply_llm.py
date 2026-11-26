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
    ApplyProvider,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun, ApplyRunStatus
from job_tracker_api.domain.llm import LlmCompletion, LlmError
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from job_tracker_api.domain.validation import ApplicationId, ApplyRunId, JobId
from job_tracker_api.services.apply_llm import (
    ApplyAnswerDrafter,
    build_llm_draft_prompt,
)
from tests.support.fakes import FakeApplicationEventRepository, job
from tests.support.fakes.builders import NOW


class FakeLlmGateway:
    """Scripted LLM gateway: replays a completion or raises."""

    def __init__(self, text: str = "{}") -> None:
        self.text = text
        self.error: Exception | None = None
        self.calls: list[dict[str, object]] = []

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        self.calls.append({"system": system, "user": user, "max_tokens": max_tokens})
        if self.error is not None:
            raise self.error
        return LlmCompletion(text=self.text, tokens_in=120, tokens_out=40, model="fake-model")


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
        from datetime import UTC, datetime

        import job_tracker_api.services.apply_llm as apply_llm

        # Fake events carry a fixed 2025 timestamp; align the budget window.
        monkeypatch.setattr(
            apply_llm,
            "_month_start",
            lambda: datetime(2025, 1, 1, tzinfo=UTC),
        )
        llm = FakeLlmGateway()
        events = FakeApplicationEventRepository()
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        events.add(
            ApplicationEventDraft(
                application_id=ApplicationId(1),
                kind=ApplicationEventKind.APPLY_LLM_DRAFT,
                payload={"tokens_in": 900, "tokens_out": 200},
            )
        )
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


class TestBuildLlmDraftPrompt:
    def test_prompt_contains_job_fields_and_non_pii_facts(self) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?", section="Extras"),)
        facts = (
            ProfileFact(
                id=1,
                key="work_authorization",
                category=FactCategory.WORK_AUTHORIZATION,
                value="Yes",
                sensitivity=FactSensitivity.NORMAL,
                created_at=NOW,
                updated_at=NOW,
            ),
            ProfileFact(
                id=2,
                key="ssn",
                category=FactCategory.DEMOGRAPHICS,
                value="123-45-6789",
                sensitivity=FactSensitivity.PII,
                created_at=NOW,
                updated_at=NOW,
            ),
        )
        system, user = build_llm_draft_prompt(
            job_title="Engineer", company="Acme", fields=fields, facts=facts
        )
        payload = json.loads(user)
        assert payload["job"] == {"title": "Engineer", "company": "Acme"}
        assert payload["fields"] == [
            {"key": "essay", "label": "Why us?", "section": "Extras", "kind": "text"}
        ]
        assert payload["facts"] == [{"key": "work_authorization", "value": "Yes"}]
        assert "123-45-6789" not in user
        assert "JSON" in system
