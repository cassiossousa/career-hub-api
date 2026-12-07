"""Apply-pipeline service construction: run service, fill service, processor.

Split from ``factory.py`` to keep the wiring module under the length cap.
Same construction rules: repositories are built per session, LLM
components stay optional/opt-in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from job_tracker_api.domain.applications import ApplicationRepository
from job_tracker_api.domain.apply_forms import AtsGateway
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
from job_tracker_api.services.apply_llm import ApplyAnswerDrafter
from job_tracker_api.services.apply_llm_cover import ApplyCoverLetterDrafter
from job_tracker_api.services.apply_politeness import ApplyInspectLimiter
from job_tracker_api.services.apply_processor import (
    ApplyRunProcessor,
    ApplyRunProcessorDeps,
)
from job_tracker_api.services.apply_runs import ApplyRunService, ApplyRunServiceDeps
from job_tracker_api.services.factory import build_salary_benchmark_service


def _application_repo(session: Session) -> ApplicationRepository:
    return SqlAlchemyApplicationRepository(session)


def build_apply_run_service(
    session: Session, *, answer_drafter: ApplyAnswerDrafter | None = None
) -> ApplyRunService:
    return ApplyRunService(
        ApplyRunServiceDeps(
            runs=SqlAlchemyApplyRunRepository(session),
            applications=_application_repo(session),
            jobs=SqlAlchemyJobRepository(session),
            resumes=SqlAlchemyResumeRepository(session),
            events=SqlAlchemyApplicationEventRepository(session),
            facts=SqlAlchemyProfileFactRepository(session),
            answer_drafter=answer_drafter,
        )
    )


def build_apply_fill_service(session: Session) -> ApplyFillService:
    return ApplyFillService(
        ApplyFillDeps(
            runs=SqlAlchemyApplyRunRepository(session),
            jobs=SqlAlchemyJobRepository(session),
            facts=SqlAlchemyProfileFactRepository(session),
            resumes=SqlAlchemyResumeRepository(session),
            portfolio=SqlAlchemyPortfolioRepository(session),
            events=SqlAlchemyApplicationEventRepository(session),
            salary=build_salary_benchmark_service(session),
        )
    )


def build_apply_run_processor(
    session: Session,
    *,
    ats: AtsGateway,
    answer_drafter: ApplyCoverLetterDrafter | None = None,
    inspect_limiter: ApplyInspectLimiter | None = None,
) -> ApplyRunProcessor:
    return ApplyRunProcessor(
        ApplyRunProcessorDeps(
            runs=SqlAlchemyApplyRunRepository(session),
            jobs=SqlAlchemyJobRepository(session),
            resumes=SqlAlchemyResumeRepository(session),
            cover_letters=SqlAlchemyCoverLetterRepository(session),
            facts=SqlAlchemyProfileFactRepository(session),
            portfolio=SqlAlchemyPortfolioRepository(session),
            events=SqlAlchemyApplicationEventRepository(session),
            ats=ats,
            salary=build_salary_benchmark_service(session),
        ),
        answer_drafter=answer_drafter,
        inspect_limiter=inspect_limiter,
    )
