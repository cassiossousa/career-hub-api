"""Recruiter interactions + ``jobs.salary_period`` pay cadence.

Two additive changes in one revision:

1. ``interactions`` table — standalone log of recruiter conversations and
   interviews (optional links to ``contacts``/``applications``/``resumes``
   with ``ON DELETE SET NULL``). See
   ``.agents/context/0045-recruiter-interactions.md`` (ADR 0045).
2. ``jobs.salary_period`` — records the cadence (``annual`` | ``monthly`` |
   ``hourly`` | ``unknown``) each disclosed salary was published in so
   percentile benchmarks never mix units. Existing rows backfill to
   ``unknown`` — honest, since their cadence was never captured.

Revision ID: 0014_interactions_salary_period
Revises: 0013_ai_tools_group
Create Date: 2026-12-21 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0014_interactions_salary_period"
down_revision = "0013_ai_tools_group"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "interactions",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("occurred_on", sa.Date, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True)),
        sa.Column("kind", sa.Text, nullable=False, server_default="conversation"),
        sa.Column("channel", sa.Text),
        sa.Column("outcome", sa.Text),
        sa.Column("contact_id", sa.BigInteger),
        sa.Column("application_id", sa.BigInteger),
        sa.Column("company", sa.Text),
        sa.Column("role", sa.Text),
        sa.Column("salary_min", sa.Integer),
        sa.Column("salary_max", sa.Integer),
        sa.Column("salary_currency", sa.String(3)),
        sa.Column("resume_kind", sa.Text),
        sa.Column("resume_ref", sa.Text),
        sa.Column("resume_id", sa.BigInteger),
        sa.Column("notes", sa.Text),
        sa.Column("transcript", sa.Text),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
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
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name="fk_interactions_contact_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_interactions_application_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            name="fk_interactions_resume_id",
            ondelete="SET NULL",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interactions_occurred_on", "interactions", ["occurred_on"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interactions_application_id", "interactions", ["application_id"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interactions_contact_id", "interactions", ["contact_id"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interactions_kind", "interactions", ["kind"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interactions_resume_id", "interactions", ["resume_id"])

    op.add_column(
        "jobs",
        sa.Column(
            "salary_period",
            sa.String(length=20),
            nullable=False,
            server_default="unknown",
        ),
    )
    op.create_check_constraint(
        "ck_jobs_salary_period",
        "jobs",
        "salary_period IN ('annual', 'monthly', 'hourly', 'unknown')",
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_constraint("ck_jobs_salary_period", "jobs", type_="check")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("jobs", "salary_period")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interactions_resume_id", table_name="interactions")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interactions_kind", table_name="interactions")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interactions_contact_id", table_name="interactions")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interactions_application_id", table_name="interactions")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interactions_occurred_on", table_name="interactions")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("interactions")
