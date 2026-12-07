"""Shared harness for apply-worker integration tests (real Postgres)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from job_tracker_api.domain.apply_forms import (
    ApplyFormField,
    ApplyFormFieldKind,
    ApplyProvider,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import AtsUnsupportedError
from job_tracker_api.domain.llm import LlmCompletion
from job_tracker_api.domain.validation import ApplicationId
from job_tracker_api.infrastructure.repositories import (
    SqlAlchemyApplicationEventRepository,
    SqlAlchemyApplicationRepository,
    SqlAlchemyApplyRunRepository,
    SqlAlchemyCoverLetterRepository,
    SqlAlchemyJobRepository,
    SqlAlchemyPortfolioRepository,
    SqlAlchemyProfileFactRepository,
    SqlAlchemyResumeRepository,
)
from job_tracker_api.services.apply_fill import ApplyFillDeps, ApplyFillService
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_processor import (
    ApplyRunProcessor,
    ApplyRunProcessorDeps,
)
from job_tracker_api.services.apply_runs import ApplyRunService, ApplyRunServiceDeps
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from tests.integration.payloads import PORTFOLIO_PAYLOAD, create_job


def seed_apply_application(client: TestClient, headers: dict[str, str], url: str) -> ApplicationId:
    client.put("/api/portfolio", json=PORTFOLIO_PAYLOAD, headers=headers)
    job = create_job(client, headers, url=url)
    created = client.post("/api/applications", json={"jobId": job["id"]}, headers=headers)
    assert created.status_code == 201, created.text
    return ApplicationId(created.json()["id"])


class StubAts:
    """Scripted ATS gateway: canned inspection; inspect-only by design (ADR 0032)."""

    def __init__(self) -> None:
        self.inspection = AtsInspection(
            fields=(
                ApplyFormField(key="email", label="Email", required=True),
                ApplyFormField(
                    key="auth",
                    label="Are you authorized to work in the US?",
                    required=True,
                ),
                ApplyFormField(
                    key="resume",
                    label="Resume",
                    kind=ApplyFormFieldKind.FILE,
                    required=True,
                ),
                ApplyFormField(key="essay", label="Why do you want to work here?"),
            )
        )

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        if provider is not ApplyProvider.GREENHOUSE:
            raise AtsUnsupportedError(f"{provider.value} inspection is not supported")
        return self.inspection


class StubLlm:
    """Deterministic LLM gateway; replays canned essays per call."""

    def __init__(self, essays: list[str] | None = None) -> None:
        self._essays = essays or ["Drafted by the stub LLM."]
        self._calls = 0

    def complete(self, *, system: str, user: str, max_tokens: int) -> LlmCompletion:
        essay = self._essays[min(self._calls, len(self._essays) - 1)]
        self._calls += 1
        return LlmCompletion(
            text=json.dumps({"answers": {"essay": essay}}),
            tokens_in=50,
            tokens_out=20,
            model="stub-llm",
        )


@dataclass
class _Repos:
    runs: SqlAlchemyApplyRunRepository
    applications: SqlAlchemyApplicationRepository
    jobs: SqlAlchemyJobRepository
    events: SqlAlchemyApplicationEventRepository
    facts: SqlAlchemyProfileFactRepository
    resumes: SqlAlchemyResumeRepository
    portfolio: SqlAlchemyPortfolioRepository
    cover_letters: SqlAlchemyCoverLetterRepository


def _repos(session: Session) -> _Repos:
    return _Repos(
        runs=SqlAlchemyApplyRunRepository(session),
        applications=SqlAlchemyApplicationRepository(session),
        jobs=SqlAlchemyJobRepository(session),
        events=SqlAlchemyApplicationEventRepository(session),
        facts=SqlAlchemyProfileFactRepository(session),
        resumes=SqlAlchemyResumeRepository(session),
        portfolio=SqlAlchemyPortfolioRepository(session),
        cover_letters=SqlAlchemyCoverLetterRepository(session),
    )


def _drafter(
    llm: StubLlm | None,
    events: SqlAlchemyApplicationEventRepository,
    llm_budget: int,
) -> ApplyCoverLetterDrafter | None:
    if llm is None:
        return None
    return ApplyCoverLetterDrafter(llm, events, model="stub-llm", monthly_token_budget=llm_budget)


def _services(
    repos: _Repos, ats: StubAts, drafter: ApplyCoverLetterDrafter | None
) -> tuple[ApplyRunService, ApplyFillService, ApplyRunProcessor]:
    service = ApplyRunService(
        ApplyRunServiceDeps(
            runs=repos.runs,
            applications=repos.applications,
            jobs=repos.jobs,
            resumes=repos.resumes,
            events=repos.events,
            facts=repos.facts,
            answer_drafter=drafter,
        )
    )
    salary = SalaryBenchmarkService(repos.jobs, repos.applications)
    fill = ApplyFillService(
        ApplyFillDeps(
            runs=repos.runs,
            jobs=repos.jobs,
            facts=repos.facts,
            resumes=repos.resumes,
            portfolio=repos.portfolio,
            events=repos.events,
            salary=salary,
        )
    )
    processor = ApplyRunProcessor(
        ApplyRunProcessorDeps(
            runs=repos.runs,
            jobs=repos.jobs,
            resumes=repos.resumes,
            cover_letters=repos.cover_letters,
            facts=repos.facts,
            portfolio=repos.portfolio,
            events=repos.events,
            ats=ats,
            salary=salary,
        ),
        answer_drafter=drafter,
    )
    return service, fill, processor


class WorkerHarness:
    """API service + worker processor sharing one session/transaction."""

    def __init__(
        self,
        connection: Connection,
        *,
        llm: StubLlm | None = None,
        llm_budget: int = 10_000,
    ) -> None:
        factory = sessionmaker(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        self.session: Session = factory()
        self.ats = StubAts()
        repos = _repos(self.session)
        drafter = _drafter(llm, repos.events, llm_budget)
        self.service, self.fill, self.processor = _services(repos, self.ats, drafter)
        self.events = repos.events
