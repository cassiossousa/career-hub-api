"""Per-application document ORM models: cover letters and resumes.

Split from ``applications.py`` to keep the pipeline-side models under the
module length cap. Re-exported through ``infrastructure.models`` so import
paths stay stable. Table definitions are unchanged — no migration.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class CoverLetterModel(Base):
    """Per-application cover letter (plain text, single locale)."""

    __tablename__ = "cover_letters"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    locale: Mapped[str] = mapped_column(sa.Text, nullable=False)
    subject: Mapped[str | None] = mapped_column(sa.Text)
    body_text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class ResumeModel(Base):
    """Per-application resume document (JSONB); one row per application."""

    __tablename__ = "resumes"
    __table_args__ = (sa.Index("ix_resumes_submitted_at", "submitted_at"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    data: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
