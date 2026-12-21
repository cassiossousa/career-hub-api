"""Unit tests for service factory wiring: each builder must inject the right deps.

Infrastructure imports are banned in ``tests/unit/services``, so repository
dependencies are asserted by implementation class name instead of isinstance.
"""

from __future__ import annotations

from typing import cast

from sqlalchemy.orm import Session

from job_tracker_api.services.applications import ApplicationService
from job_tracker_api.services.contacts import ContactService
from job_tracker_api.services.cover_letters import CoverLetterService
from job_tracker_api.services.export import ExportService
from job_tracker_api.services.factory import (
    build_application_service,
    build_contact_service,
    build_cover_letter_service,
    build_export_service,
    build_filter_preset_service,
    build_interview_service,
    build_job_service,
    build_match_service,
    build_offer_service,
    build_portfolio_service,
    build_profile_fact_service,
    build_resume_service,
    build_salary_benchmark_service,
    build_skill_service,
    build_touchpoint_service,
)
from job_tracker_api.services.filter_presets import FilterPresetService
from job_tracker_api.services.interviews import InterviewService
from job_tracker_api.services.jobs import JobService
from job_tracker_api.services.matching import MatchService
from job_tracker_api.services.offers import OfferService
from job_tracker_api.services.portfolio import PortfolioService
from job_tracker_api.services.profile_facts import ProfileFactService
from job_tracker_api.services.resumes import ResumeService
from job_tracker_api.services.salary_benchmark import SalaryBenchmarkService
from job_tracker_api.services.skills import SkillService
from job_tracker_api.services.touchpoints import TouchpointService


def _session() -> Session:
    # Repositories only store the session; no query runs during construction.
    return cast(Session, object())


def _impl_name(dep: object) -> str:
    return type(dep).__name__


def test_build_job_service_wires_repositories() -> None:
    service = build_job_service(_session())
    assert isinstance(service, JobService)
    deps = vars(service)
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"
    assert _impl_name(deps["_portfolio"]) == "DerivedPortfolioRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_notes"]) == "SqlAlchemyJobNoteRepository"


def test_build_application_service_wires_deps() -> None:
    service = build_application_service(_session())
    assert isinstance(service, ApplicationService)
    deps = vars(service)
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"
    assert _impl_name(deps["_portfolio"]) == "DerivedPortfolioRepository"
    assert _impl_name(deps["_resumes"]) == "DerivedResumeRepository"
    assert _impl_name(deps["_events"]) == "SqlAlchemyApplicationEventRepository"


def test_build_interview_service_wires_repositories() -> None:
    service = build_interview_service(_session())
    assert isinstance(service, InterviewService)
    deps = vars(service)
    assert _impl_name(deps["_interviews"]) == "SqlAlchemyInterviewRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"


def test_build_touchpoint_service_wires_repositories() -> None:
    service = build_touchpoint_service(_session())
    assert isinstance(service, TouchpointService)
    deps = vars(service)
    assert _impl_name(deps["_touchpoints"]) == "SqlAlchemyTouchpointRepository"
    assert _impl_name(deps["_contacts"]) == "SqlAlchemyContactRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_resumes"]) == "DerivedResumeRepository"


def test_build_contact_service_shares_contact_repo() -> None:
    service = build_contact_service(_session())
    assert isinstance(service, ContactService)
    deps = vars(service)
    assert _impl_name(deps["_contacts"]) == "SqlAlchemyContactRepository"
    assert _impl_name(deps["_links"]) == "SqlAlchemyContactRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"


def test_build_cover_letter_service_wires_repositories() -> None:
    service = build_cover_letter_service(_session())
    assert isinstance(service, CoverLetterService)
    deps = vars(service)
    assert _impl_name(deps["_letters"]) == "SqlAlchemyCoverLetterRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"


def test_build_offer_service_wires_repositories() -> None:
    service = build_offer_service(_session())
    assert isinstance(service, OfferService)
    deps = vars(service)
    assert _impl_name(deps["_offers"]) == "SqlAlchemyOfferRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"


def test_build_portfolio_service_wires_repository() -> None:
    service = build_portfolio_service(_session())
    assert isinstance(service, PortfolioService)
    portfolio = vars(service)["_portfolio"]
    assert _impl_name(portfolio) == "DerivedPortfolioRepository"
    assert _impl_name(vars(portfolio)["_inner"]) == "SqlAlchemyPortfolioRepository"
    assert _impl_name(vars(portfolio)["_skills"]) == "SqlAlchemySkillRepository"


def test_build_resume_service_wires_repositories() -> None:
    service = build_resume_service(_session())
    assert isinstance(service, ResumeService)
    deps = vars(service)
    resumes = deps["_resumes"]
    assert _impl_name(resumes) == "DerivedResumeRepository"
    assert _impl_name(vars(resumes)["_inner"]) == "SqlAlchemyResumeRepository"
    assert _impl_name(vars(resumes)["_skills"]) == "SqlAlchemySkillRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"


def test_build_match_service_wires_repositories() -> None:
    service = build_match_service(_session())
    assert isinstance(service, MatchService)
    deps = vars(service)
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"
    assert _impl_name(deps["_portfolio"]) == "DerivedPortfolioRepository"
    assert _impl_name(deps["_resumes"]) == "DerivedResumeRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"


def test_build_salary_benchmark_service_wires_fx_provider() -> None:
    service = build_salary_benchmark_service(_session())
    assert isinstance(service, SalaryBenchmarkService)
    deps = vars(service)
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_fx"]) == "OpenErApiFxRateProvider"


def test_build_skill_service_wires_repositories() -> None:
    service = build_skill_service(_session())
    assert isinstance(service, SkillService)
    deps = vars(service)
    assert _impl_name(deps["_skills"]) == "SqlAlchemySkillRepository"
    assert _impl_name(deps["_resumes"]) == "DerivedResumeRepository"


def test_build_filter_preset_service_wires_repository() -> None:
    service = build_filter_preset_service(_session())
    assert isinstance(service, FilterPresetService)
    assert _impl_name(vars(service)["_presets"]) == "SqlAlchemyFilterPresetRepository"


def test_build_export_service_wires_repositories() -> None:
    service = build_export_service(_session())
    assert isinstance(service, ExportService)
    deps = vars(service)
    assert _impl_name(deps["_applications"]) == "SqlAlchemyApplicationRepository"
    assert _impl_name(deps["_jobs"]) == "SqlAlchemyJobRepository"


def test_build_profile_fact_service_wires_repository() -> None:
    service = build_profile_fact_service(_session())
    assert isinstance(service, ProfileFactService)
    assert _impl_name(vars(service)["_facts"]) == "SqlAlchemyProfileFactRepository"


def _assert_session_wiring(service: object, session: Session) -> None:
    """Every ``_session`` reachable from ``service`` must be ``session``.

    Factory mutants that swap ``session`` for ``None`` keep the repository
    classes intact, so class-name assertions alone cannot see them.
    """
    stack: list[tuple[object, int]] = [(service, 0)]
    seen: set[int] = set()
    while stack:
        obj, depth = stack.pop()
        if depth > 5 or id(obj) in seen:
            continue
        seen.add(id(obj))
        state = getattr(obj, "__dict__", None)
        if not isinstance(state, dict):
            continue
        if "_session" in state:
            assert state["_session"] is session
        stack.extend((value, depth + 1) for value in state.values())


def test_factory_services_share_the_request_session() -> None:
    session = _session()
    for build in (
        build_job_service,
        build_application_service,
        build_interview_service,
        build_touchpoint_service,
        build_contact_service,
        build_cover_letter_service,
        build_offer_service,
        build_portfolio_service,
        build_resume_service,
        build_match_service,
        build_salary_benchmark_service,
        build_skill_service,
        build_filter_preset_service,
        build_export_service,
        build_profile_fact_service,
    ):
        _assert_session_wiring(build(session), session)
