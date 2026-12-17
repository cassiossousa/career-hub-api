"""SQLAlchemy repositories, one module per aggregate.

Re-exports keep ``infrastructure.repositories`` import paths stable; see
``.agents/context/0010-job-tracker-domain.md``.
"""

from __future__ import annotations

from job_tracker_api.infrastructure.repositories.application_events import (
    SqlAlchemyApplicationEventRepository as SqlAlchemyApplicationEventRepository,
)
from job_tracker_api.infrastructure.repositories.applications import (
    SqlAlchemyApplicationRepository as SqlAlchemyApplicationRepository,
)
from job_tracker_api.infrastructure.repositories.apply_runs import (
    SqlAlchemyApplyRunRepository as SqlAlchemyApplyRunRepository,
)
from job_tracker_api.infrastructure.repositories.contacts import (
    SqlAlchemyContactRepository as SqlAlchemyContactRepository,
)
from job_tracker_api.infrastructure.repositories.cover_letters import (
    SqlAlchemyCoverLetterRepository as SqlAlchemyCoverLetterRepository,
)
from job_tracker_api.infrastructure.repositories.filter_presets import (
    SqlAlchemyFilterPresetRepository as SqlAlchemyFilterPresetRepository,
)
from job_tracker_api.infrastructure.repositories.ingestion_runs import (
    SqlAlchemyIngestionRunRepository as SqlAlchemyIngestionRunRepository,
)
from job_tracker_api.infrastructure.repositories.interviews import (
    SqlAlchemyInterviewRepository as SqlAlchemyInterviewRepository,
)
from job_tracker_api.infrastructure.repositories.job_notes import (
    SqlAlchemyJobNoteRepository as SqlAlchemyJobNoteRepository,
)
from job_tracker_api.infrastructure.repositories.jobs import (
    SqlAlchemyJobRepository as SqlAlchemyJobRepository,
)
from job_tracker_api.infrastructure.repositories.offers import (
    SqlAlchemyOfferRepository as SqlAlchemyOfferRepository,
)
from job_tracker_api.infrastructure.repositories.portfolio import (
    SqlAlchemyPortfolioRepository as SqlAlchemyPortfolioRepository,
)
from job_tracker_api.infrastructure.repositories.profile_facts import (
    SqlAlchemyProfileFactRepository as SqlAlchemyProfileFactRepository,
)
from job_tracker_api.infrastructure.repositories.resumes import (
    SqlAlchemyResumeRepository as SqlAlchemyResumeRepository,
)
from job_tracker_api.infrastructure.repositories.skills import (
    SqlAlchemySkillRepository as SqlAlchemySkillRepository,
)
from job_tracker_api.infrastructure.repositories.touchpoints import (
    SqlAlchemyTouchpointRepository as SqlAlchemyTouchpointRepository,
)

__all__ = sorted(
    name for name in globals() if name.startswith("SqlAlchemy") and name.endswith("Repository")
)
