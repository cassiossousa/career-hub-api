"""Unit tests for shared resume/portfolio basics resolution."""

from __future__ import annotations

from dataclasses import replace

import pytest

from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.validation import ApplicationId
from job_tracker_api.services.apply_basics import (
    PortfolioBasicsRequiredError,
    resolve_basics,
)
from job_tracker_api.services.apply_basics import (
    portfolio_basics as service_portfolio_basics,
)
from tests.support.fakes import (
    FakePortfolioRepository,
    FakeResumeRepository,
    portfolio,
    portfolio_basics,
    resume_content,
)


class TestPortfolioBasics:
    def test_returns_first_document_basics(self) -> None:
        repo = FakePortfolioRepository(portfolio())
        assert service_portfolio_basics(repo) == portfolio_basics()

    def test_raises_when_no_portfolio(self) -> None:
        repo = FakePortfolioRepository(None)
        with pytest.raises(PortfolioBasicsRequiredError):
            service_portfolio_basics(repo)


class TestResolveBasics:
    def test_resume_basics_win_over_portfolio(self) -> None:
        resumes = FakeResumeRepository()
        app_id = ApplicationId(3)
        distinct = PortfolioBasics(full_name="Resume Person", location="Porto")
        resumes.upsert_for_application(
            app_id, replace(resume_content(), basics=distinct), submitted=False
        )
        basics = resolve_basics(resumes, FakePortfolioRepository(portfolio()), app_id)
        assert basics == distinct

    def test_falls_back_to_portfolio_without_resume(self) -> None:
        basics = resolve_basics(
            FakeResumeRepository(), FakePortfolioRepository(portfolio()), ApplicationId(3)
        )
        assert basics == portfolio_basics()

    def test_raises_when_neither_exists(self) -> None:
        with pytest.raises(PortfolioBasicsRequiredError):
            resolve_basics(FakeResumeRepository(), FakePortfolioRepository(None), ApplicationId(3))
