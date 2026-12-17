"""Catalog-side ORM models: portfolio singleton, jobs, technical skills.

Re-exported through ``infrastructure.models`` so import paths stay stable.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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
        sa.Index("ix_jobs_closed_at", "closed_at"),
        sa.Index("ix_jobs_discarded_at", "discarded_at"),
        sa.CheckConstraint("salary_min IS NULL OR salary_min >= 0", name="ck_jobs_salary_min"),
        sa.CheckConstraint("salary_max IS NULL OR salary_max >= 0", name="ck_jobs_salary_max"),
        sa.CheckConstraint(
            "salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max",
            name="ck_jobs_salary_order",
        ),
        sa.CheckConstraint("char_length(currency) = 3", name="ck_jobs_currency"),
        sa.CheckConstraint(
            "salary_period IN ('annual', 'monthly', 'hourly', 'unknown')",
            name="ck_jobs_salary_period",
        ),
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
    salary_period: Mapped[str] = mapped_column(
        sa.String(20), nullable=False, server_default="unknown"
    )
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    requirements: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    filter_result: Mapped[str] = mapped_column(sa.Text, nullable=False, default="unevaluated")
    is_favorite: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, default=False, server_default=sa.false()
    )
    discarded_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(sa.Text), nullable=False, server_default=sa.text("'{}'::text[]")
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class FilterPresetModel(Base):
    """Named, scoped blob of list-filter parameters."""

    __tablename__ = "filter_presets"
    __table_args__ = (sa.UniqueConstraint("name", name="uq_filter_presets_name"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    scope: Mapped[str] = mapped_column(sa.Text, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime,
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
    )


class IngestionRunModel(Base):
    """Audit record for one ingestion run (API- or worker-triggered)."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (sa.Index("ix_ingestion_runs_source_started", "source", "started_at"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False)
    fetched: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    inserted: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(sa.Text)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    finished_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )


class SkillGroupModel(Base):
    """User-managed skill-group catalog entry (slug name + ordering)."""

    __tablename__ = "skill_groups"
    __table_args__ = (sa.UniqueConstraint("name", name="uq_skill_groups_name"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    position: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )


class TechnicalSkillModel(Base):
    """Canonical technical skill -> skill-group mapping."""

    __tablename__ = "technical_skills"
    __table_args__ = (
        sa.UniqueConstraint("name_key", name="uq_technical_skills_name_key"),
        sa.Index("ix_technical_skills_group", "group"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.Text, nullable=False)
    name_key: Mapped[str] = mapped_column(sa.Text, nullable=False)
    group: Mapped[str] = mapped_column(
        sa.Text,
        sa.ForeignKey("skill_groups.name", onupdate="CASCADE", ondelete="RESTRICT"),
        nullable=False,
    )
    labels: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )


class ProfileFactModel(Base):
    """One canonical fact (``work_authorization``, ``salary_expectation``, …)."""

    __tablename__ = "profile_facts"
    __table_args__ = (sa.Index("ix_profile_facts_category", "category"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    key: Mapped[str] = mapped_column(sa.Text, nullable=False, unique=True)
    category: Mapped[str] = mapped_column(sa.Text, nullable=False)
    value: Mapped[str] = mapped_column(sa.Text, nullable=False)
    sensitivity: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="normal")
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )


class SkillGroupLabelModel(Base):
    """Per-locale display labels for one skill group."""

    __tablename__ = "skill_group_labels"
    __table_args__ = (sa.UniqueConstraint("group", name="uq_skill_group_labels_group"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    group: Mapped[str] = mapped_column(
        sa.Text,
        sa.ForeignKey("skill_groups.name", onupdate="CASCADE", ondelete="CASCADE"),
        nullable=False,
    )
    labels: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sa.text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
