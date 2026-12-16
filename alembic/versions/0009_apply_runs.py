"""Apply runs: ``apply_runs`` table for automated application attempts.

One row per automated apply attempt; the partial unique index enforces a
single active run per application. See ADR 0029.

Revision ID: 0009_apply_runs
Revises: 0008_profile_facts
Create Date: 2026-12-12 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

# revision identifiers, used by Alembic.
revision = "0009_apply_runs"
down_revision = "0008_profile_facts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "apply_runs",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "application_id",
            sa.BigInteger,
            sa.ForeignKey("applications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.BigInteger,
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.Text, nullable=False, server_default="queued"),
        sa.Column("provider", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("form_fields", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("proposed_answers", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result", JSONB),
        sa.Column("artifacts", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    # migration-lint: allow non-concurrent index — new table, no existing rows to lock
    op.create_index("ix_apply_runs_status_created", "apply_runs", ["status", "created_at"])
    # migration-lint: allow non-concurrent index — new table, no existing rows to lock
    op.create_index("ix_apply_runs_application_id", "apply_runs", ["application_id"])
    # migration-lint: allow non-concurrent index — new table, no existing rows to lock
    op.create_index("ix_apply_runs_job_id", "apply_runs", ["job_id"])
    # migration-lint: allow non-concurrent index — new table, no existing rows to lock
    op.create_index(
        "uq_apply_runs_active_application",
        "apply_runs",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN "
            "('queued','inspecting','ready_for_review','approved','submitting','needs_human')"
        ),
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("uq_apply_runs_active_application", table_name="apply_runs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_apply_runs_application_id", table_name="apply_runs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_apply_runs_job_id", table_name="apply_runs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_apply_runs_status_created", table_name="apply_runs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("apply_runs")
