"""SQLAlchemy ORM models for the job-tracker schema.

Schema authority lives in ``alembic/versions/``; these models must stay in
sync (``alembic check`` drift gate). Portfolio is a singleton JSONB document;
jobs carry requirements as a JSONB array; applications link job+portfolio.
Models live in ``catalog.py``, ``applications.py``, ``application_documents.py``,
``apply_runs.py``, ``job_notes.py``, and ``touchpoints.py``; this package
``__init__`` re-exports them so
``infrastructure.models`` import paths stay stable.
"""

from __future__ import annotations

from job_tracker_api.infrastructure.models.application_documents import (
    CoverLetterModel,
    ResumeModel,
)
from job_tracker_api.infrastructure.models.applications import (
    ApplicationContactModel,
    ApplicationEventModel,
    ApplicationModel,
    ContactModel,
    InterviewModel,
    OfferModel,
)
from job_tracker_api.infrastructure.models.apply_runs import ApplyRunModel
from job_tracker_api.infrastructure.models.catalog import (
    FilterPresetModel,
    IngestionRunModel,
    JobModel,
    PortfolioModel,
    ProfileFactModel,
    SkillGroupLabelModel,
    SkillGroupModel,
    TechnicalSkillModel,
)
from job_tracker_api.infrastructure.models.job_notes import JobNoteModel
from job_tracker_api.infrastructure.models.touchpoints import TouchpointModel

__all__ = [
    "ApplicationContactModel",
    "ApplicationEventModel",
    "ApplicationModel",
    "ApplyRunModel",
    "ContactModel",
    "CoverLetterModel",
    "FilterPresetModel",
    "IngestionRunModel",
    "InterviewModel",
    "JobModel",
    "JobNoteModel",
    "OfferModel",
    "PortfolioModel",
    "ProfileFactModel",
    "ResumeModel",
    "SkillGroupLabelModel",
    "SkillGroupModel",
    "TechnicalSkillModel",
    "TouchpointModel",
]
