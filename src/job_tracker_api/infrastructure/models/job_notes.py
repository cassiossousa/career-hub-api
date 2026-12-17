"""Job-note ORM model: user annotations on catalog job postings.

Re-exported through ``infrastructure.models`` so import paths stay stable.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class JobNoteModel(Base):
    """Note attached to a job posting; cascades with the job."""

    __tablename__ = "job_notes"
    __table_args__ = (sa.Index("ix_job_notes_job_id", "job_id"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
