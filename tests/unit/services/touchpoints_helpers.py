"""Shared wiring for TouchpointService unit tests."""

from __future__ import annotations

from datetime import date

from job_tracker_api.domain.applications import ApplicationDraft
from job_tracker_api.domain.validation import ApplicationId, JobId, PortfolioId
from job_tracker_api.services.touchpoints import TouchpointService
from tests.support.fakes import (
    FakeApplicationRepository,
    FakeContactRepository,
    FakeResumeRepository,
    FakeTouchpointRepository,
)

ON = date(2026, 1, 10)


def _service() -> tuple[
    TouchpointService,
    FakeTouchpointRepository,
    FakeContactRepository,
    FakeApplicationRepository,
    FakeResumeRepository,
]:
    touchpoints = FakeTouchpointRepository()
    contacts = FakeContactRepository()
    apps = FakeApplicationRepository()
    resumes = FakeResumeRepository()
    service = TouchpointService(touchpoints, contacts, apps, resumes)
    return service, touchpoints, contacts, apps, resumes


def _application(apps: FakeApplicationRepository, job_id: int = 1) -> ApplicationId:
    return apps.add(ApplicationDraft(job_id=JobId(job_id)), PortfolioId(1)).id
