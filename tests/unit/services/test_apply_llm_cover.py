"""Unit tests for services/apply_llm_cover.py — LLM cover-letter drafting."""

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
from tests.support.fakes import FakeApplicationEventRepository, job
from tests.support.fakes.llm import FakeLlmGateway


class TestDraftCoverLetter:
    def test_returns_letter_and_records_event(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.text = json.dumps({"letter": "Dear Acme, I am excited."})
        letter = llm_drafter.draft_cover_letter(
            run=llm_run, job=job(7), facts=[], resume_excerpt="Ada — engineer"
        )
        assert letter == "Dear Acme, I am excited."
        assert len(fake_llm.calls) == 1
        event = llm_events.events[-1]
        assert event.payload["target"] == "cover_letter"
        assert event.payload["drafted"] == 1
        assert event.payload["tokens_in"] == 120

    def test_raw_prose_fallback(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = "Dear Acme,\n\nI am excited to apply."
        letter = llm_drafter.draft_cover_letter(
            run=llm_run, job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is not None
        assert letter.startswith("Dear Acme")

    def test_empty_letter_returns_none(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.text = json.dumps({"letter": "   "})
        letter = llm_drafter.draft_cover_letter(
            run=llm_run, job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert llm_events.events[-1].payload["drafted"] == 0

    def test_llm_error_returns_none_and_audits(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        llm_events: FakeApplicationEventRepository,
    ) -> None:
        fake_llm.error = LlmError("provider down")
        letter = llm_drafter.draft_cover_letter(
            run=llm_run, job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert llm_events.events[-1].payload["error"] == "provider down"
        assert llm_events.events[-1].payload["target"] == "cover_letter"

    def test_budget_exhausted_returns_none(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
        exhausted_llm_events: FakeApplicationEventRepository,
    ) -> None:
        letter = llm_drafter.draft_cover_letter(
            run=llm_run, job=job(7), facts=[], resume_excerpt=""
        )
        assert letter is None
        assert fake_llm.calls == []
        assert exhausted_llm_events.events[-1].payload["target"] == "cover_letter"


class TestMaybeDraftCoverLetter:
    @staticmethod
    def _field() -> ApplyFormField:
        return ApplyFormField(key="cover", label="Cover letter", kind=ApplyFormFieldKind.FILE)

    def test_drafts_and_proposes_file_answer(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fake_llm.text = json.dumps({"letter": "Dear Acme"})
        answers: dict[str, ProposedAnswer] = {}
        letter = llm_drafter.maybe_draft_cover_letter(
            run=llm_run,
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

    def test_skips_when_cover_letter_exists(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        letter = llm_drafter.maybe_draft_cover_letter(
            run=llm_run,
            job=job(7),
            fields=(self._field(),),
            answers={},
            facts=[],
            has_cover_letter=True,
            resume=None,
        )
        assert letter is None
        assert fake_llm.calls == []

    def test_skips_when_no_cover_letter_field(
        self,
        llm_run: ApplyRun,
        llm_drafter: ApplyCoverLetterDrafter,
        fake_llm: FakeLlmGateway,
    ) -> None:
        fields = (ApplyFormField(key="essay", label="Why us?"),)
        letter = llm_drafter.maybe_draft_cover_letter(
            run=llm_run,
            job=job(7),
            fields=fields,
            answers={},
            facts=[],
            has_cover_letter=False,
            resume=None,
        )
        assert letter is None
        assert fake_llm.calls == []
