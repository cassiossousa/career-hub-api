"""User-managed skill groups: ``skill_groups`` table + group FKs.

``skill_groups`` replaces the closed ``SkillCategory`` enum: each row is a
slug ``name`` plus a ``position`` for display ordering. The six legacy
categories are seeded in their original enum order. ``technical_skills.group``
and ``skill_group_labels.group`` become real foreign keys — renames cascade,
labels die with their group, and skill rows restrict group deletion.
See ADR 0021 (amended) and the skills context file.

Revision ID: 0011_skill_groups
Revises: 0010_manual_submit
Create Date: 2026-11-28 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0011_skill_groups"
down_revision = "0010_manual_submit"
branch_labels = None
depends_on = None

_SEED_GROUPS = (
    ("frontend", 0),
    ("backend", 1),
    ("databases", 2),
    ("distributed", 3),
    ("cloud", 4),
    ("testing", 5),
)


def upgrade() -> None:
    op.create_table(
        "skill_groups",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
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
        sa.UniqueConstraint("name", name="uq_skill_groups_name"),
    )
    op.bulk_insert(
        sa.table(
            "skill_groups",
            sa.column("name", sa.Text),
            sa.column("position", sa.Integer),
        ),
        [{"name": name, "position": position} for name, position in _SEED_GROUPS],
    )
    # migration-lint: allow new FKs on small catalog tables — brief lock is acceptable
    op.create_foreign_key(
        "fk_technical_skills_group",
        "technical_skills",
        "skill_groups",
        ["group"],
        ["name"],
        onupdate="CASCADE",
        ondelete="RESTRICT",
    )
    # migration-lint: allow new FKs on small catalog tables — brief lock is acceptable
    op.create_foreign_key(
        "fk_skill_group_labels_group",
        "skill_group_labels",
        "skill_groups",
        ["group"],
        ["name"],
        onupdate="CASCADE",
        ondelete="CASCADE",
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_constraint("fk_skill_group_labels_group", "skill_group_labels", type_="foreignkey")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_constraint("fk_technical_skills_group", "technical_skills", type_="foreignkey")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("skill_groups")
