"""Unit tests for services/apply_llm.py — LLM answer drafting + redraft."""

from __future__ import annotations

import json

from job_tracker_api.domain.application_events import ApplicationEventKind
from job_tracker_api.domain.apply_forms import (
    ApplyAnswerSource,
    ApplyFormField,
    ProposedAnswer,
)
from job_tracker_api.domain.apply_runs import ApplyRun
from job_tracker_api.domain.llm import LlmError
from job_tracker_api.domain.profile_facts import FactSensitivity
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from tests.support.fakes import FakeApplicationEventRepository, job
from tests.support.fakes.llm import FakeLlmGateway

from .apply_llm_helpers import _fact


class TestApplyAnswerDrafter:
    def test_drafts_free_text_and_records_event(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "I love Acme's mission."}})
        fields = (ApplyFormField(key="essay", label="Why do you want to work here?"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        answer = answers["essay"]
        assert answer.source is ApplyAnswerSource.AI
        assert answer.value == "I love Acme's mission."
        assert answer.confidence < 1.0
        assert len(fake_llm.calls) == 1
        event = llm_events.events[-1]
        assert event.kind is ApplicationEventKind.APPLY_LLM_DRAFT
        assert event.payload["tokens_in"] == 120
        assert event.payload["tokens_out"] == 40
        assert event.payload["drafted"] == 1
        assert "I love Acme" not in json.dumps(event.payload)

    def test_no_candidates_skips_llm(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fields = (ApplyFormField(key="salary", label="Salary expectation"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        assert answers == {}
        assert fake_llm.calls == []
        assert llm_events.events == []

    def test_budget_exhausted_skips_call_and_audits(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        exhausted_llm_events: FakeApplicationEventRepository,
    ) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        assert answers == {}
        assert fake_llm.calls == []
        assert "budget" in str(exhausted_llm_events.events[-1].payload.get("error"))

    def test_llm_error_keeps_answers_and_audits(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.error = LlmError("provider down")
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        assert answers == {}
        assert llm_events.events[-1].payload["error"] == "provider down"

    def test_malformed_completion_yields_no_drafts(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.text = "not json at all"
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        assert answers == {}
        assert llm_events.events[-1].payload["drafted"] == 0

    def test_ignores_unknown_keys_and_non_string_values(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps(
            {
                "answers": {
                    "essay": "Real answer",
                    "not_a_field": "hallucinated",
                    "essay2": 42,
                }
            }
        )
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        answers = llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=[])
        assert set(answers) == {"essay"}

    def test_existing_answers_are_not_overwritten(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"answers": {"essay": "AI draft"}})
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        existing = {"essay": ProposedAnswer("manual", ApplyAnswerSource.MANUAL, 1.0)}
        answers = llm_drafter.draft(
            run=llm_run, job=job(7), fields=fields, answers=existing, facts=[]
        )
        assert answers["essay"].source is ApplyAnswerSource.MANUAL
        assert fake_llm.calls == []

    def test_pii_facts_excluded_from_prompt(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        facts = [_fact("passport", sensitivity=FactSensitivity.PII)]
        llm_drafter.draft(run=llm_run, job=job(7), fields=fields, answers={}, facts=facts)
        assert "passport-value" not in str(fake_llm.calls[0]["user"])
