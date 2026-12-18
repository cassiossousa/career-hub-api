"""Repository decorators that populate derived ``skill_groups`` on read.

Stored portfolio/resume documents no longer carry curated skill groups:
``skill_groups`` is derived at read time from Work Experience bullets and
Projects text against the technical-skill catalog (see
``domain.skill_derivation``). Decorating the repositories keeps every
consumer — API responses, match scoring, apply artifacts, tailoring
prompts — on the same derived view without each service re-deriving.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from job_tracker_api.domain.portfolio import (
    Portfolio,
    PortfolioContent,
    PortfolioRepository,
    SkillGroup,
)
from job_tracker_api.domain.portfolio_filters import PortfolioFilters
from job_tracker_api.domain.resumes import (
    Resume,
    ResumeContent,
    ResumeRepository,
)
from job_tracker_api.domain.skill_derivation import derive_skill_groups
from job_tracker_api.domain.skills import (
    SkillRepository,
    TechnicalSkill,
    skill_name_key,
)
from job_tracker_api.domain.validation import ApplicationId, ResumeId


def _catalog_context(
    skills: SkillRepository,
) -> tuple[dict[str, TechnicalSkill], dict[str, int]]:
    catalog = {skill_name_key(skill.name): skill for skill in skills.list_catalog()}
    positions = {group.name: group.position for group in skills.list_groups()}
    return catalog, positions


def with_derived_skill_groups[ContentT: (ResumeContent, PortfolioContent)](
    content: ContentT,
    catalog: Mapping[str, TechnicalSkill],
    group_positions: Mapping[str, int],
) -> ContentT:
    """Return ``content`` with ``skill_groups`` replaced by derived groups."""
    derivation = derive_skill_groups(content.experience, content.projects, catalog, group_positions)
    groups = tuple(
        SkillGroup(
            category=group.category,
            items=tuple(item.name for item in group.items),
        )
        for group in derivation.groups
    )
    return replace(content, skill_groups=groups)


def _derive_resume(
    resume: Resume,
    catalog: Mapping[str, TechnicalSkill],
    group_positions: Mapping[str, int],
) -> Resume:
    return replace(
        resume,
        content=with_derived_skill_groups(resume.content, catalog, group_positions),
    )


def _derive_portfolio(
    portfolio: Portfolio,
    catalog: Mapping[str, TechnicalSkill],
    group_positions: Mapping[str, int],
) -> Portfolio:
    documents = {
        locale: with_derived_skill_groups(document, catalog, group_positions)
        for locale, document in portfolio.documents.items()
    }
    return replace(portfolio, documents=documents)


class DerivedResumeRepository:
    """``ResumeRepository`` decorator deriving ``skill_groups`` per read."""

    def __init__(self, inner: ResumeRepository, skills: SkillRepository) -> None:
        self._inner = inner
        self._skills = skills

    def _derive_optional(self, resume: Resume | None) -> Resume | None:
        if resume is None:
            return None
        catalog, positions = _catalog_context(self._skills)
        return _derive_resume(resume, catalog, positions)

    def get(self, resume_id: ResumeId) -> Resume | None:
        return self._derive_optional(self._inner.get(resume_id))

    def get_by_application(self, application_id: ApplicationId) -> Resume | None:
        return self._derive_optional(self._inner.get_by_application(application_id))

    def list(self, *, limit: int, offset: int) -> tuple[list[Resume], int]:
        resumes, total = self._inner.list(limit=limit, offset=offset)
        catalog, positions = _catalog_context(self._skills)
        return [_derive_resume(resume, catalog, positions) for resume in resumes], total

    def upsert_for_application(
        self,
        application_id: ApplicationId,
        content: ResumeContent,
        *,
        submitted: bool,
    ) -> Resume:
        resume = self._inner.upsert_for_application(application_id, content, submitted=submitted)
        catalog, positions = _catalog_context(self._skills)
        return _derive_resume(resume, catalog, positions)

    def mark_submitted(self, application_id: ApplicationId) -> None:
        self._inner.mark_submitted(application_id)


class DerivedPortfolioRepository:
    """``PortfolioRepository`` decorator deriving per-locale ``skill_groups``."""

    def __init__(self, inner: PortfolioRepository, skills: SkillRepository) -> None:
        self._inner = inner
        self._skills = skills

    def get(self) -> Portfolio | None:
        portfolio = self._inner.get()
        if portfolio is None:
            return None
        catalog, positions = _catalog_context(self._skills)
        return _derive_portfolio(portfolio, catalog, positions)

    def upsert(
        self,
        locale: str,
        content: PortfolioContent,
        filters: PortfolioFilters | None,
    ) -> Portfolio:
        portfolio = self._inner.upsert(locale, content, filters)
        catalog, positions = _catalog_context(self._skills)
        return _derive_portfolio(portfolio, catalog, positions)
