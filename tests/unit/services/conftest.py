"""Shared fixtures for apply-run service tests (fakes + both services)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

import job_tracker_api.services.apply_llm as apply_llm
from job_tracker_api.domain.application_events import (
    ApplicationEventDraft,
    ApplicationEventKind,
)
from job_tracker_api.domain.apply_forms import (
    ApplyProvider,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import (
    ApplyRun,
    ApplyRunStatus,
)
from job_tracker_api.domain.validation import (
    ApplicationId,
    ApplyRunId,
    JobId,
)
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from tests.support.fakes import FakeApplicationEventRepository
from tests.support.fakes.builders import NOW
from tests.support.fakes.llm import FakeLlmGateway

from .apply_harness import ApplyHarness, make_inspection


@pytest.fixture
def harness() -> ApplyHarness:
    return ApplyHarness()


@pytest.fixture
def inspection() -> AtsInspection:
    return make_inspection()


@pytest.fixture
def llm_run() -> ApplyRun:
    return ApplyRun(
        id=ApplyRunId(1),
        application_id=ApplicationId(9),
        job_id=JobId(7),
        status=ApplyRunStatus.INSPECTING,
        provider=ApplyProvider.GREENHOUSE,
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def fake_llm() -> FakeLlmGateway:
    return FakeLlmGateway()


@pytest.fixture
def llm_events() -> FakeApplicationEventRepository:
    return FakeApplicationEventRepository()


@pytest.fixture
def llm_drafter(
    fake_llm: FakeLlmGateway, llm_events: FakeApplicationEventRepository
) -> ApplyCoverLetterDrafter:
    return ApplyCoverLetterDrafter(
        fake_llm, llm_events, model="fake-model", monthly_token_budget=10_000
    )


@pytest.fixture
def exhausted_llm_events(
    monkeypatch: pytest.MonkeyPatch, llm_events: FakeApplicationEventRepository
) -> FakeApplicationEventRepository:
    """Events repo with the monthly LLM token budget already spent."""
    monkeypatch.setattr(apply_llm, "_month_start", lambda: datetime(2025, 1, 1, tzinfo=UTC))
    llm_events.add(
        ApplicationEventDraft(
            application_id=ApplicationId(1),
            kind=ApplicationEventKind.APPLY_LLM_DRAFT,
            payload={"tokens_in": 20_000, "tokens_out": 0},
        )
    )
    return llm_events
