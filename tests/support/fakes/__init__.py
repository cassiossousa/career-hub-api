"""In-memory fake repositories and entity builders shared by test suites.

Re-exports keep ``tests.support.fakes`` import paths stable. Modules are named
``*_repository.py``/``builders.py`` so no module name can shadow a builder.
"""

from __future__ import annotations

from tests.support.fakes.application_event_repository import (
    FakeApplicationEventRepository,
)
from tests.support.fakes.application_repository import FakeApplicationRepository
from tests.support.fakes.apply_run_repository import FakeApplyRunRepository
from tests.support.fakes.builders import (
    NOW,
    job,
    job_draft,
    portfolio,
    portfolio_basics,
    portfolio_content,
    resume_content,
)
from tests.support.fakes.contact_repository import FakeContactRepository
from tests.support.fakes.cover_letter_repository import FakeCoverLetterRepository
from tests.support.fakes.filter_preset_repository import FakeFilterPresetRepository
from tests.support.fakes.ingestion_run_repository import FakeIngestionRunRepository
from tests.support.fakes.interview_repository import FakeInterviewRepository
from tests.support.fakes.job_note_repository import FakeJobNoteRepository
from tests.support.fakes.job_repository import FakeJobRepository
from tests.support.fakes.offer_repository import FakeOfferRepository
from tests.support.fakes.portfolio_repository import FakePortfolioRepository
from tests.support.fakes.profile_fact_repository import FakeProfileFactRepository
from tests.support.fakes.resume_repository import FakeResumeRepository
from tests.support.fakes.skill_repository import FakeSkillRepository
from tests.support.fakes.touchpoint_repository import FakeTouchpointRepository

__all__ = [
    "NOW",
    "FakeApplicationEventRepository",
    "FakeApplicationRepository",
    "FakeApplyRunRepository",
    "FakeContactRepository",
    "FakeCoverLetterRepository",
    "FakeFilterPresetRepository",
    "FakeIngestionRunRepository",
    "FakeInterviewRepository",
    "FakeJobNoteRepository",
    "FakeJobRepository",
    "FakeOfferRepository",
    "FakePortfolioRepository",
    "FakeProfileFactRepository",
    "FakeResumeRepository",
    "FakeSkillRepository",
    "FakeTouchpointRepository",
    "job",
    "job_draft",
    "portfolio",
    "portfolio_basics",
    "portfolio_content",
    "resume_content",
]
