"""SQLAlchemy repositories, one module per aggregate.

Re-exports keep ``infrastructure.repositories`` import paths stable; see
``docs/adr/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from job_tracker_api.infrastructure.repositories.applications import (
    SqlAlchemyApplicationRepository,
)
from job_tracker_api.infrastructure.repositories.jobs import SqlAlchemyJobRepository
from job_tracker_api.infrastructure.repositories.portfolio import (
    SqlAlchemyPortfolioRepository,
)
from job_tracker_api.infrastructure.repositories.resumes import SqlAlchemyResumeRepository

__all__ = [
    "SqlAlchemyApplicationRepository",
    "SqlAlchemyJobRepository",
    "SqlAlchemyPortfolioRepository",
    "SqlAlchemyResumeRepository",
]
