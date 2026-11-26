"""Profile facts store: ``profile_facts`` table.

Canonical key→value answers for recurring employer application questions
(work authorization, sponsorship, salary, relocation, links). See ADR 0027.

Revision ID: 0008_profile_facts
Revises: 0007_job_closed_at
Create Date: 2026-12-11 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0008_profile_facts"
down_revision = "0007_job_closed_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profile_facts",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("key", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("sensitivity", sa.Text, nullable=False, server_default="normal"),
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
        sa.UniqueConstraint("key", name="uq_profile_facts_key"),
    )
    # migration-lint: allow non-concurrent index — new table, no existing rows to lock
    op.create_index("ix_profile_facts_category", "profile_facts", ["category"])
    # migration-lint: allow non-concurrent index — applications table is small;
    # brief lock is acceptable (same precedent as 0007_job_closed_at)
    op.create_index("ix_applications_portfolio_id", "applications", ["portfolio_id"])


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_applications_portfolio_id", table_name="applications")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_profile_facts_category", table_name="profile_facts")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("profile_facts")
