"""Application-side ORM models: pipeline, events, interviews, contacts,
offers, cover letters, resumes.

Re-exported through ``infrastructure.models`` so import paths stay stable.
"""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class ApplicationModel(Base):
    """Application pipeline entry: one per job, bound to the portfolio."""

    __tablename__ = "applications"
    __table_args__ = (
        sa.Index("ix_applications_status", "status"),
        sa.Index("ix_applications_applied_at", "applied_at"),
        sa.Index("ix_applications_portfolio_id", "portfolio_id"),
        sa.Index(
            "ix_applications_follow_up_at",
            "follow_up_at",
            postgresql_where=sa.text("follow_up_at IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    portfolio_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("portfolio.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(sa.Text, nullable=False, default="saved")
    notes: Mapped[str | None] = mapped_column(sa.Text)
    applied_at: Mapped[date | None] = mapped_column(sa.Date)
    status_changed_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    follow_up_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'::text[]")
    )


class ApplicationEventModel(Base):
    """Immutable timeline entry for an application (audit log)."""

    __tablename__ = "application_events"
    __table_args__ = (
        sa.Index(
            "ix_application_events_application_created",
            "application_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(sa.Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class InterviewModel(Base):
    """Scheduled interview round for an application."""

    __tablename__ = "interviews"
    __table_args__ = (
        sa.Index("ix_interviews_scheduled_at", "scheduled_at"),
        sa.Index("ix_interviews_application_id", "application_id"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    scheduled_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    duration_minutes: Mapped[int | None] = mapped_column(sa.Integer)
    mode: Mapped[str] = mapped_column(sa.Text, nullable=False, default="video")
    outcome: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="pending")
    round_label: Mapped[str | None] = mapped_column(sa.Text)
    location: Mapped[str | None] = mapped_column(sa.Text)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class ContactModel(Base):
    """Reusable contact (recruiter, interviewer, referrer)."""

    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    role: Mapped[str | None] = mapped_column(sa.Text)
    email: Mapped[str | None] = mapped_column(sa.Text)
    phone: Mapped[str | None] = mapped_column(sa.Text)
    linkedin_url: Mapped[str | None] = mapped_column(sa.Text)
    company: Mapped[str | None] = mapped_column(sa.Text)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class ApplicationContactModel(Base):
    """Join: contact ↔ application, at most one primary per application."""

    __tablename__ = "application_contacts"
    __table_args__ = (
        sa.Index("ix_application_contacts_contact_id", "contact_id"),
        sa.Index(
            "uq_application_contacts_primary",
            "application_id",
            unique=True,
            postgresql_where=sa.text("is_primary"),
        ),
    )

    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        primary_key=True,
    )
    contact_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("contacts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    is_primary: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class OfferModel(Base):
    """Compensation offer recorded for an application."""

    __tablename__ = "offers"
    __table_args__ = (
        sa.Index("ix_offers_application_id", "application_id"),
        sa.Index("ix_offers_status", "status"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(sa.String(3), nullable=False)
    salary_min: Mapped[int | None] = mapped_column(sa.Integer)
    salary_max: Mapped[int | None] = mapped_column(sa.Integer)
    equity_notes: Mapped[str | None] = mapped_column(sa.Text)
    benefits_notes: Mapped[str | None] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(sa.String(20), nullable=False, server_default="received")
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    notes: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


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
