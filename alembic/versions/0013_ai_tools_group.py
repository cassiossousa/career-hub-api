"""Seed the ``ai-tools`` skill group and its Cursor/Claude catalog entries.

The portfolio derives its Skills section from bullet ``skills[]`` tags and
project ``technologies``; AI-assisted development tools needed a first-class
group instead of folding into ``cloud``. Group labels ship for ``en`` and
``pt-BR`` so both locales render without an API round-trip. Skill names are
proper nouns and stay unlabeled (canonical ``name`` is the display fallback).
The seed is conflict-safe: rows that already exist are left untouched.
See ADR 0021 (amended) and the skills context file.

Revision ID: 0013_ai_tools_group
Revises: 0012_apply_fill
Create Date: 2026-12-20 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0013_ai_tools_group"
down_revision = "0012_apply_fill"
branch_labels = None
depends_on = None

_GROUP = "ai-tools"
_SKILLS = (
    ("Cursor", "cursor"),
    ("Claude", "claude"),
)
_GROUP_LABELS = {"en": "AI Tools", "pt-BR": "Ferramentas de IA"}


def upgrade() -> None:
    bind = op.get_bind()
    groups = sa.table(
        "skill_groups",
        sa.column("name", sa.Text),
        sa.column("position", sa.Integer),
    )
    position = bind.execute(
        sa.select(sa.func.coalesce(sa.func.max(groups.c.position), -1) + 1)
    ).scalar_one()
    bind.execute(
        postgresql.insert(groups)
        .values(name=_GROUP, position=position)
        .on_conflict_do_nothing(index_elements=["name"])
    )
    skills = sa.table(
        "technical_skills",
        sa.column("name", sa.Text),
        sa.column("name_key", sa.Text),
        sa.column("group", sa.Text),
        sa.column("labels", postgresql.JSONB),
    )
    bind.execute(
        postgresql.insert(skills)
        .values(
            [
                {"name": name, "name_key": name_key, "group": _GROUP, "labels": {}}
                for name, name_key in _SKILLS
            ]
        )
        .on_conflict_do_nothing(index_elements=["name_key"])
    )
    group_labels = sa.table(
        "skill_group_labels",
        sa.column("group", sa.Text),
        sa.column("labels", postgresql.JSONB),
    )
    bind.execute(
        postgresql.insert(group_labels)
        .values(group=_GROUP, labels=_GROUP_LABELS)
        .on_conflict_do_nothing(index_elements=["group"])
    )


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.execute(sa.text("DELETE FROM skill_group_labels WHERE \"group\" = 'ai-tools'"))
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.execute(sa.text("DELETE FROM technical_skills WHERE \"group\" = 'ai-tools'"))
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.execute(sa.text("DELETE FROM skill_groups WHERE name = 'ai-tools'"))
