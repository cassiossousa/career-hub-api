"""Interaction ORM model: log of recruiter conversations/interviews.

Re-exported through ``infrastructure.models`` so import paths stay stable.
See ``.agents/context/0045-recruiter-interactions.md``.
"""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class InteractionModel(Base):
    """Logged recruiter interaction (conversation, interview, outreach)."""

    __tablename__ = "interactions"
    __table_args__ = (
        sa.Index("ix_interactions_occurred_on", "occurred_on"),
        sa.Index("ix_interactions_application_id", "application_id"),
        sa.Index("ix_interactions_contact_id", "contact_id"),
        sa.Index("ix_interactions_kind", "kind"),
        sa.Index("ix_interactions_resume_id", "resume_id"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    occurred_on: Mapped[date] = mapped_column(sa.Date, nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    kind: Mapped[str] = mapped_column(sa.Text, nullable=False, default="conversation")
    channel: Mapped[str | None] = mapped_column(sa.Text)
    outcome: Mapped[str | None] = mapped_column(sa.Text)
    contact_id: Mapped[int | None] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("contacts.id", ondelete="SET NULL"),
    )
    application_id: Mapped[int | None] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="SET NULL"),
    )
    company: Mapped[str | None] = mapped_column(sa.Text)
    role: Mapped[str | None] = mapped_column(sa.Text)
    salary_min: Mapped[int | None] = mapped_column(sa.Integer)
    salary_max: Mapped[int | None] = mapped_column(sa.Integer)
    salary_currency: Mapped[str | None] = mapped_column(sa.String(3))
    resume_kind: Mapped[str | None] = mapped_column(sa.Text)
    resume_ref: Mapped[str | None] = mapped_column(sa.Text)
    resume_id: Mapped[int | None] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("resumes.id", ondelete="SET NULL"),
    )
    notes: Mapped[str | None] = mapped_column(sa.Text)
    transcript: Mapped[str | None] = mapped_column(sa.Text)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'::text[]")
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
