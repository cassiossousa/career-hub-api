"""Apply-run ORM model: automated application attempts per application.

Re-exported through ``infrastructure.models`` so import paths stay stable.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from job_tracker_api.infrastructure.database import Base
from job_tracker_api.infrastructure.types import UtcDateTime


class ApplyRunModel(Base):
    """One automated apply attempt: queued -> review -> submitted/failed."""

    __tablename__ = "apply_runs"
    __table_args__ = (
        sa.Index("ix_apply_runs_status_created", "status", "created_at"),
        sa.Index("ix_apply_runs_application_id", "application_id"),
        sa.Index("ix_apply_runs_job_id", "job_id"),
        sa.Index(
            "uq_apply_runs_active_application",
            "application_id",
            unique=True,
            postgresql_where=sa.text(
                "status IN ('queued','inspecting','ready_for_review','approved',"
                "'awaiting_fill','filling','filled','needs_human')"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_id: Mapped[int] = mapped_column(
        sa.BigInteger,
        sa.ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="queued")
    provider: Mapped[str] = mapped_column(sa.Text, nullable=False, server_default="unknown")
    form_fields: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
    )
    proposed_answers: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    artifacts: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
    )
    attempt: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    error: Mapped[str | None] = mapped_column(sa.Text)
    submitted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()
    )
