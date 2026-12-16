"""Drop the stored ``jobs.match_score`` column.

Match scores are computed at request time by the deterministic runtime
matcher and never persisted — see ``.agents/context/0015-runtime-match-scoring.md``.
The column only ever held placeholder values writable via the API; dropping
it is safe but still destructive, so take a backup before deploying.

Revision ID: 0003_drop_match_score
Revises: 0002_resumes_localized_docs
Create Date: 2026-11-19 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0003_drop_match_score"
down_revision = "0002_resumes_localized_docs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_jobs_match_score", table_name="jobs")
    op.drop_constraint("ck_jobs_match_score", "jobs", type_="check")
    # migration-lint: allow match_score held only API-writable placeholder
    # values; scores are now computed at runtime and never stored (ADR 0015)
    op.drop_column("jobs", "match_score")


def downgrade() -> None:
    op.add_column("jobs", sa.Column("match_score", sa.Integer))
    op.create_check_constraint(
        "ck_jobs_match_score",
        "jobs",
        "match_score IS NULL OR match_score BETWEEN 0 AND 100",
    )
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.create_index("ix_jobs_match_score", "jobs", ["match_score"])
