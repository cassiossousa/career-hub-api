"""Ingestion pipeline: ``ingestion_runs`` audit table.

Records every scraper run (API- or worker-triggered) with per-source
fetched/inserted/updated/failed counts and a bounded error message.
See ``.agents/context/0024-ingestion-pipeline.md``.

Revision ID: 0005_ingestion_pipeline
Revises: 0004_application_depth
Create Date: 2026-11-21 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0005_ingestion_pipeline"
down_revision = "0004_application_depth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("fetched", sa.Integer, nullable=False, server_default="0"),
        sa.Column("inserted", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated", sa.Integer, nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index(
        "ix_ingestion_runs_source_started",
        "ingestion_runs",
        ["source", "started_at"],
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_ingestion_runs_source_started", table_name="ingestion_runs")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("ingestion_runs")
