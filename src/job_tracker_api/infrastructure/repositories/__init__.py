"""SQLAlchemy repositories, one module per aggregate.

Re-exports keep ``infrastructure.repositories`` import paths stable; see
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from job_tracker_api.infrastructure.repositories.application_events import (
    SqlAlchemyApplicationEventRepository,
)
from job_tracker_api.infrastructure.repositories.applications import (
    SqlAlchemyApplicationRepository,
)
from job_tracker_api.infrastructure.repositories.apply_runs import (
    SqlAlchemyApplyRunRepository,
)
from job_tracker_api.infrastructure.repositories.contacts import (
    SqlAlchemyContactRepository,
)
from job_tracker_api.infrastructure.repositories.cover_letters import (
    SqlAlchemyCoverLetterRepository,
)
from job_tracker_api.infrastructure.repositories.filter_presets import (
    SqlAlchemyFilterPresetRepository,
)
from job_tracker_api.infrastructure.repositories.ingestion_runs import (
    SqlAlchemyIngestionRunRepository,
)
from job_tracker_api.infrastructure.repositories.interactions import (
    SqlAlchemyInteractionRepository,
)
from job_tracker_api.infrastructure.repositories.interviews import (
    SqlAlchemyInterviewRepository,
)
from job_tracker_api.infrastructure.repositories.jobs import SqlAlchemyJobRepository
from job_tracker_api.infrastructure.repositories.offers import (
    SqlAlchemyOfferRepository,
)
from job_tracker_api.infrastructure.repositories.portfolio import (
    SqlAlchemyPortfolioRepository,
)
from job_tracker_api.infrastructure.repositories.profile_facts import (
    SqlAlchemyProfileFactRepository,
)
from job_tracker_api.infrastructure.repositories.resumes import SqlAlchemyResumeRepository
from job_tracker_api.infrastructure.repositories.skills import (
    SqlAlchemySkillRepository,
)

__all__ = [
    "SqlAlchemyApplicationEventRepository",
    "SqlAlchemyApplicationRepository",
    "SqlAlchemyApplyRunRepository",
    "SqlAlchemyContactRepository",
    "SqlAlchemyCoverLetterRepository",
    "SqlAlchemyFilterPresetRepository",
    "SqlAlchemyIngestionRunRepository",
    "SqlAlchemyInteractionRepository",
    "SqlAlchemyInterviewRepository",
    "SqlAlchemyJobRepository",
    "SqlAlchemyOfferRepository",
    "SqlAlchemyPortfolioRepository",
    "SqlAlchemyProfileFactRepository",
    "SqlAlchemyResumeRepository",
    "SqlAlchemySkillRepository",
]
