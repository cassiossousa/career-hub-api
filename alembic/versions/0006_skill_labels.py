"""Skill localization: ``labels`` maps on skills + ``skill_group_labels``.

``technical_skills.labels`` is a JSONB locale -> label map (absent locale
falls back to the canonical ``name``). ``skill_group_labels`` stores the same
map per ``SkillCategory`` group so the catalog UI can localize group names.
See ADR 0021.

Revision ID: 0006_skill_labels
Revises: 0005_ingestion_pipeline
Create Date: 2026-12-01 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0006_skill_labels"
down_revision = "0005_ingestion_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "technical_skills",
        sa.Column(
            "labels",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_table(
        "skill_group_labels",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("group", sa.Text, nullable=False),
        sa.Column(
            "labels",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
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
        sa.UniqueConstraint("group", name="uq_skill_group_labels_group"),
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("skill_group_labels")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("technical_skills", "labels")
