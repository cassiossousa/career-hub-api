"""Tests for the opt-in LLM requirement extractor and its ingestion wiring."""

from __future__ import annotations

from dataclasses import replace

from job_tracker_api.domain.job_documents import (
    Requirement,
    RequirementClassification,
)
from job_tracker_api.domain.job_types import JobSource
from job_tracker_api.domain.llm import LlmCompletion, LlmError
from job_tracker_api.services.requirement_extract_llm import (
    LlmRequirementExtractor,
    _parse_requirements,
)
from tests.support.ingestion_stubs import StubFetcher, ingested_item

from .ingestion_helpers import build_ingestion_service


class FakeLlmGateway:
    def __init__(self, text: str = "{}", *, error: Exception | None = None) -> None:
        self._text = text
        self._error = error
        self.calls = 0

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return LlmCompletion(text=self._text, tokens_in=100, tokens_out=50, model="test-model")


def _extractor(gateway: FakeLlmGateway, budget: int = 10_000) -> LlmRequirementExtractor:
    return LlmRequirementExtractor(gateway, model="test-model", monthly_token_budget=budget)


def test_parse_required_and_preferred_weights() -> None:
    reqs = _parse_requirements(
        '{"required": ["Python 3.11+", "FastAPI"], "preferred": ["Kubernetes"]}'
    )
    assert reqs is not None
    assert [(r.text, r.weight) for r in reqs] == [
        ("Python 3.11+", 7),
        ("FastAPI", 7),
        ("Kubernetes", 3),
    ]


def test_parse_rejects_non_json_and_missing_lists() -> None:
    assert _parse_requirements("no json here") is None
    assert _parse_requirements('{"required": "not a list"}') == ()
    assert _parse_requirements("[]") is None


def test_extract_success_maps_completion() -> None:
    gateway = FakeLlmGateway('{"required": ["Go"], "preferred": []}')
    reqs = _extractor(gateway).extract(title="Dev", description="long text")
    assert reqs is not None
    assert [r.text for r in reqs] == ["Go"]
    assert gateway.calls == 1


def test_extract_llm_error_returns_none() -> None:
    gateway = FakeLlmGateway(error=LlmError("boom"))
    assert _extractor(gateway).extract(title="t", description="d") is None


def test_extract_parse_failure_returns_none() -> None:
    gateway = FakeLlmGateway("garbage")
    assert _extractor(gateway).extract(title="t", description="d") is None


def test_extract_budget_exhausted_returns_none() -> None:
    gateway = FakeLlmGateway('{"required": ["Go"]}')
    extractor = _extractor(gateway, budget=100)
    # First call spends 150 tokens (100 in + 50 out) -> over the 100 budget.
    assert extractor.extract(title="t", description="d") is not None
    assert extractor.extract(title="t", description="d") is None
    assert gateway.calls == 1


def test_extract_zero_budget_never_calls() -> None:
    gateway = FakeLlmGateway('{"required": ["Go"]}')
    assert _extractor(gateway, budget=0).extract(title="t", description="d") is None
    assert gateway.calls == 0


class _StubExtractor:
    def __init__(self, result: tuple[Requirement, ...] | None) -> None:
        self._result = result
        self.calls: list[tuple[str, str]] = []

    def extract(self, *, title: str, description: str) -> tuple[Requirement, ...] | None:
        self.calls.append((title, description))
        return self._result


def _long_description() -> str:
    return ("Descrição longa da vaga. " * 30)[:500]


def test_ingestion_llm_enriches_sparse_requirements() -> None:
    extractor = _StubExtractor(
        (
            Requirement(
                text="Python",
                classification=RequirementClassification.UNPROVEN,
                weight=7,
            ),
        )
    )
    item = replace(ingested_item(), description=_long_description())
    service, _, jobs = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (item,))},
        requirement_extractor=extractor,
    )
    service.run_source(JobSource.REMOTE)
    assert extractor.calls
    assert extractor.calls[0][0] == "Backend Dev"
    assert [r.text for r in jobs.jobs[0].requirements] == ["Python"]


def test_ingestion_skips_llm_when_heuristic_sufficient() -> None:
    extractor = _StubExtractor(())
    desc = "Requisitos\n- Python\n- FastAPI\n- Postgres\n- Docker\n" + _long_description()
    item = replace(ingested_item(), description=desc)
    service, _, jobs = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (item,))},
        requirement_extractor=extractor,
    )
    service.run_source(JobSource.REMOTE)
    assert extractor.calls == []
    assert len(jobs.jobs[0].requirements) == 4


def test_ingestion_llm_prioritizes_source_score_order() -> None:
    extractor = _StubExtractor(
        (
            Requirement(
                text="Go",
                classification=RequirementClassification.UNPROVEN,
                weight=7,
            ),
        )
    )
    low = replace(
        ingested_item("https://remoteok.com/j/low", external_id="low"),
        title="Low Score",
        description=_long_description(),
        source_score=1.0,
    )
    high = replace(
        ingested_item("https://remoteok.com/j/high", external_id="high"),
        title="High Score",
        description=_long_description(),
        source_score=9.0,
    )
    service, _, _ = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (low, high))},
        requirement_extractor=extractor,
    )
    service.run_source(JobSource.REMOTE)
    assert [title for title, _ in extractor.calls] == ["High Score", "Low Score"]


def test_ingestion_llm_none_keeps_heuristic() -> None:
    extractor = _StubExtractor(None)
    desc = "Requisitos\n- Python\n" + _long_description()
    item = replace(ingested_item(), description=desc)
    service, _, jobs = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (item,))},
        requirement_extractor=extractor,
    )
    service.run_source(JobSource.REMOTE)
    assert [r.text for r in jobs.jobs[0].requirements] == ["Python"]


def test_ingestion_llm_preserves_emphasis_requirements() -> None:
    extractor = _StubExtractor(
        (
            Requirement(
                text="Python",
                classification=RequirementClassification.UNPROVEN,
                weight=7,
            ),
            Requirement(
                text="Kubernetes",
                classification=RequirementClassification.UNPROVEN,
                weight=7,
            ),
        )
    )
    item = replace(
        ingested_item(),
        description=_long_description(),
        emphasized=("Kubernetes",),
    )
    service, _, jobs = build_ingestion_service(
        {JobSource.REMOTE: StubFetcher(JobSource.REMOTE, (item,))},
        requirement_extractor=extractor,
    )
    service.run_source(JobSource.REMOTE)
    reqs = jobs.jobs[0].requirements
    # The LLM's duplicate of the emphasized term folds away; the
    # posting-flagged weight survives the wholesale replacement.
    assert [(r.text, r.weight) for r in reqs] == [("Kubernetes", 9), ("Python", 7)]
