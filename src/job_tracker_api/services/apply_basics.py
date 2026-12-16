"""Shared resume/portfolio basics resolution for apply flows.

Both the inspect-time answer proposer (``apply_processor``) and the
fill-plan builder (``apply_fill``) need the same ``PortfolioBasics``:
the application's resume basics when present, else the first portfolio
document's basics. Extracted so the precedence rule lives in one place.
"""

from __future__ import annotations

from job_tracker_api.domain.portfolio import PortfolioRepository
from job_tracker_api.domain.portfolio_content import PortfolioBasics
from job_tracker_api.domain.resumes import ResumeRepository
from job_tracker_api.domain.validation import ApplicationId


class PortfolioBasicsRequiredError(RuntimeError):
    """Raised when no resume/portfolio basics exist to resolve answers."""


def portfolio_basics(portfolio: PortfolioRepository) -> PortfolioBasics:
    """Return the first portfolio document's basics, or raise."""
    stored = portfolio.get()
    if stored is None or not stored.documents:
        raise PortfolioBasicsRequiredError("portfolio document required for auto-apply")
    return next(iter(stored.documents.values())).basics


def resolve_basics(
    resumes: ResumeRepository,
    portfolio: PortfolioRepository,
    application_id: ApplicationId,
) -> PortfolioBasics:
    """Return resume basics for the application, else portfolio basics."""
    resume = resumes.get_by_application(application_id)
    if resume is not None:
        return resume.content.basics
    return portfolio_basics(portfolio)
