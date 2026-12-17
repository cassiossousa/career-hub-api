"""Job annotations: favorites, soft-discard, and per-job notes.

Three additive changes in one revision:

1. ``jobs.is_favorite`` — user-starred postings, surfaced as a list filter.
2. ``jobs.discarded_at`` — soft-delete timestamp; discarded jobs are
   excluded from ``GET /api/jobs`` by default and restorable at any time.
3. ``job_notes`` table — user notes attached to catalog postings
   (``ON DELETE CASCADE`` with the job).

Revision ID: 0015_job_annotations
Revises: 0014_touchpoints_salary_period
Create Date: 2026-12-16 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0015_job_annotations"
down_revision = "0014_touchpoints_salary_period"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "is_favorite",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column("jobs", sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True))
    # migration-lint: allow non-concurrent index — jobs table is small; brief lock is acceptable
    op.create_index("ix_jobs_discarded_at", "jobs", ["discarded_at"])

    op.create_table(
        "job_notes",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("job_id", sa.BigInteger, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name="fk_job_notes_job_id",
            ondelete="CASCADE",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_job_notes_job_id", "job_notes", ["job_id"])


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_job_notes_job_id", table_name="job_notes")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("job_notes")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_jobs_discarded_at", table_name="jobs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("jobs", "discarded_at")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("jobs", "is_favorite")
