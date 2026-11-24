"""Job closure tracking: ``jobs.closed_at``.

Set by the ingestion service when a job disappears from a fetcher that
declares ``full_enumeration`` (complete source listing). Cleared by
``upsert_seen`` when the posting reappears. See ADR 0024.

Revision ID: 0007_job_closed_at
Revises: 0006_skill_labels
Create Date: 2026-12-10 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0007_job_closed_at"
down_revision = "0006_skill_labels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    # migration-lint: allow non-concurrent index — jobs table is small; brief lock is acceptable
    op.create_index("ix_jobs_closed_at", "jobs", ["closed_at"])


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_jobs_closed_at", table_name="jobs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("jobs", "closed_at")
