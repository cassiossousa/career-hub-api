"""In-memory fake repositories and entity builders shared by test suites.

Re-exports keep ``tests.support.fakes`` import paths stable. Modules are named
``*_repository.py``/``builders.py`` so no module name can shadow a builder.
"""

from __future__ import annotations

from tests.support.fakes.application_repository import FakeApplicationRepository
from tests.support.fakes.builders import (
    NOW,
    job,
    job_draft,
    portfolio,
    portfolio_basics,
    portfolio_content,
    resume_content,
)
from tests.support.fakes.job_repository import FakeJobRepository
from tests.support.fakes.portfolio_repository import FakePortfolioRepository
from tests.support.fakes.resume_repository import FakeResumeRepository

__all__ = [
    "NOW",
    "FakeApplicationRepository",
    "FakeJobRepository",
    "FakePortfolioRepository",
    "FakeResumeRepository",
    "job",
    "job_draft",
    "portfolio",
    "portfolio_basics",
    "portfolio_content",
    "resume_content",
]
