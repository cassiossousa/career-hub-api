"""SQLAlchemy ORM models for the job-tracker schema.

Schema authority lives in ``alembic/versions/``; these models must stay in
sync (``alembic check`` drift gate). Portfolio is a singleton JSONB document;
jobs carry requirements as a JSONB array; applications link job+portfolio.
"""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class PortfolioModel(Base):
    """Singleton portfolio row; ``data`` holds the whole JSONB document."""

    __tablename__ = "portfolio"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    singleton_key: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    data: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )


class JobModel(Base):
    """Job posting with match/filter metadata."""

    __tablename__ = "jobs"
    __table_args__ = (
        sa.UniqueConstraint("url", name="uq_jobs_url"),
        sa.Index(
            "uq_jobs_source_external_id",
            "source",
            "external_id",
            unique=True,
            postgresql_where=sa.text("external_id IS NOT NULL"),
        ),
        sa.Index("ix_jobs_level", "level"),
        sa.Index("ix_jobs_area", "area"),
        sa.Index("ix_jobs_source", "source"),
        sa.Index("ix_jobs_filter_result", "filter_result"),
        sa.Index("ix_jobs_posted_at", "posted_at"),
        sa.Index("ix_jobs_last_seen_at", "last_seen_at"),
        sa.Index("ix_jobs_match_score", "match_score"),
        sa.CheckConstraint(
            "match_score IS NULL OR match_score BETWEEN 0 AND 100",
            name="ck_jobs_match_score",
        ),
        sa.CheckConstraint("salary_min IS NULL OR salary_min >= 0", name="ck_jobs_salary_min"),
        sa.CheckConstraint("salary_max IS NULL OR salary_max >= 0", name="ck_jobs_salary_max"),
        sa.CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max",
            name="ck_jobs_salary_order",
        ),
        sa.CheckConstraint("char_length(currency) = 3", name="ck_jobs_currency"),
        sa.CheckConstraint("posted_at IS NULL OR posted_at <= now()", name="ck_jobs_posted_at"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)
    external_id: Mapped[str | None] = mapped_column(sa.Text)
    url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    title: Mapped[str] = mapped_column(sa.Text, nullable=False)
    company: Mapped[str] = mapped_column(sa.Text, nullable=False)
    location: Mapped[str] = mapped_column(sa.Text, nullable=False)
    area: Mapped[str] = mapped_column(sa.Text, nullable=False)
    level: Mapped[str] = mapped_column(sa.Text, nullable=False)
    contract_type: Mapped[str | None] = mapped_column(sa.Text)
    description: Mapped[str] = mapped_column(sa.Text, nullable=False, default="")
    remote: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)
    salary_min: Mapped[int | None] = mapped_column(sa.Integer)
    salary_max: Mapped[int | None] = mapped_column(sa.Integer)
    currency: Mapped[str] = mapped_column(sa.String(3), nullable=False, default="BRL")
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    match_score: Mapped[int | None] = mapped_column(sa.Integer)
    requirements: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    filter_result: Mapped[str] = mapped_column(sa.Text, nullable=False, default="unevaluated")
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class ApplicationModel(Base):
    """Application pipeline entry: one per job, bound to the portfolio."""

    __tablename__ = "applications"
    __table_args__ = (
        sa.Index("ix_applications_status", "status"),
        sa.Index("ix_applications_applied_at", "applied_at"),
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
