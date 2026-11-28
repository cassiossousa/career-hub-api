"""Initial job-tracker schema: portfolio, jobs, applications.

Replaces the removed messages schema — migration history was rewritten, so
fresh deploys just run ``alembic upgrade head``. Any environment stamped at
the old ``0001_initial_messages`` revision must be reset manually (see
README). See .agents/context/0010-job-tracker-domain.md.

Revision ID: 0001_initial_job_tracker
Revises:
Create Date: 2025-01-01 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0001_initial_job_tracker"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "portfolio",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("singleton_key", sa.Text, nullable=False),
        sa.Column("data", postgresql.JSONB, nullable=False),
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
        sa.UniqueConstraint("singleton_key", name="uq_portfolio_singleton_key"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("external_id", sa.Text),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("company", sa.Text, nullable=False),
        sa.Column("location", sa.Text, nullable=False),
        sa.Column("area", sa.Text, nullable=False),
        sa.Column("level", sa.Text, nullable=False),
        sa.Column("contract_type", sa.Text),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("remote", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("salary_min", sa.Integer),
        sa.Column("salary_max", sa.Integer),
        sa.Column("currency", sa.String(3), nullable=False, server_default="BRL"),
        sa.Column("posted_at", sa.DateTime(timezone=True)),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("match_score", sa.Integer),
        sa.Column(
            "requirements",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("filter_result", sa.Text, nullable=False, server_default="unevaluated"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("url", name="uq_jobs_url"),
        sa.CheckConstraint(
            "match_score IS NULL OR match_score BETWEEN 0 AND 100", name="ck_jobs_match_score"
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
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index(
        "uq_jobs_source_external_id",
        "jobs",
        ["source", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_level", "jobs", ["level"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_area", "jobs", ["area"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_source", "jobs", ["source"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_filter_result", "jobs", ["filter_result"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_posted_at", "jobs", ["posted_at"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_last_seen_at", "jobs", ["last_seen_at"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_jobs_match_score", "jobs", ["match_score"])
    op.create_table(
        "applications",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("job_id", sa.BigInteger, nullable=False),
        sa.Column("portfolio_id", sa.BigInteger, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="saved"),
        sa.Column("notes", sa.Text),
        sa.Column("applied_at", sa.Date),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_applications_job_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["portfolio_id"],
            ["portfolio.id"],
            name="fk_applications_portfolio_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("job_id", name="uq_applications_job_id"),
    )
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_applications_status", "applications", ["status"])
    # migration-lint: allow initial schema creation — tables are empty, non-concurrent is safe
    op.create_index("ix_applications_applied_at", "applications", ["applied_at"])


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_applications_applied_at", table_name="applications")
    op.drop_index("ix_applications_status", table_name="applications")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("applications")
    op.drop_index("ix_jobs_match_score", table_name="jobs")
    op.drop_index("ix_jobs_last_seen_at", table_name="jobs")
    op.drop_index("ix_jobs_posted_at", table_name="jobs")
    op.drop_index("ix_jobs_filter_result", table_name="jobs")
    op.drop_index("ix_jobs_source", table_name="jobs")
    op.drop_index("ix_jobs_area", table_name="jobs")
    op.drop_index("ix_jobs_level", table_name="jobs")
    op.drop_index("uq_jobs_source_external_id", table_name="jobs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("jobs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("portfolio")
