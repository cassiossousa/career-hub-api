# pylint: disable=too-many-lines
"""Application depth: events, follow-ups, tags, interviews, updated_at.

Adds ``application_events`` (immutable audit log), ``applications.follow_up_at``
(scheduled follow-up timestamp), ``applications.tags`` (slug array),
``applications.updated_at`` (row mtime for deterministic calendar DTSTAMP),
and the ``interviews`` table (scheduled rounds per application).
Also adds ``cover_letters`` and ``technical_skills`` (canonical skill ->
group catalog used to derive resume technical-skills sections — ADR 0021),
``jobs.tags`` plus the ``filter_presets`` table (named, scoped blobs of
list-filter parameters — ADR 0022); they ride this revision because the
single-migration gate allows only one pending revision. See
``.agents/context/0016-application-depth.md``,
``.agents/context/0017-interviews-calendar.md``, ``.agents/context/0020-cover-letters.md``,
``.agents/context/0021-technical-skills.md``, and ``.agents/context/0022-filter-presets.md``.

Revision ID: 0004_application_depth
Revises: 0003_drop_match_score
Create Date: 2026-11-20 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision = "0004_application_depth"
down_revision = "0003_drop_match_score"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "application_events",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column(
            "payload",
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
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_application_events_application_id",
            ondelete="CASCADE",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index(
        "ix_application_events_application_created",
        "application_events",
        ["application_id", "created_at"],
    )
    op.create_table(
        "interviews",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer),
        sa.Column("mode", sa.Text, nullable=False, server_default="video"),
        sa.Column("outcome", sa.Text, nullable=False, server_default="pending"),
        sa.Column("round_label", sa.Text),
        sa.Column("location", sa.Text),
        sa.Column("notes", sa.Text),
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
            ["application_id"],
            ["applications.id"],
            name="fk_interviews_application_id",
            ondelete="CASCADE",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interviews_scheduled_at", "interviews", ["scheduled_at"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_interviews_application_id", "interviews", ["application_id"])
    op.add_column("applications", sa.Column("follow_up_at", sa.DateTime(timezone=True)))
    op.add_column(
        "applications",
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
    )
    op.add_column(
        "applications",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index(
        "ix_applications_follow_up_at",
        "applications",
        ["follow_up_at"],
        postgresql_where=sa.text("follow_up_at IS NOT NULL"),
    )
    op.create_table(
        "contacts",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("role", sa.Text),
        sa.Column("email", sa.Text),
        sa.Column("phone", sa.Text),
        sa.Column("linkedin_url", sa.Text),
        sa.Column("company", sa.Text),
        sa.Column("notes", sa.Text),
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
    )
    op.create_table(
        "application_contacts",
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("contact_id", sa.BigInteger, nullable=False),
        sa.Column("is_primary", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("application_id", "contact_id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_application_contacts_application_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["contact_id"],
            ["contacts.id"],
            name="fk_application_contacts_contact_id",
            ondelete="CASCADE",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_application_contacts_contact_id", "application_contacts", ["contact_id"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index(
        "uq_application_contacts_primary",
        "application_contacts",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )
    op.create_table(
        "offers",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("salary_min", sa.Integer),
        sa.Column("salary_max", sa.Integer),
        sa.Column("equity_notes", sa.Text),
        sa.Column("benefits_notes", sa.Text),
        sa.Column("status", sa.String(20), nullable=False, server_default="received"),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("notes", sa.Text),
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
            ["application_id"],
            ["applications.id"],
            name="fk_offers_application_id",
            ondelete="CASCADE",
        ),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_offers_application_id", "offers", ["application_id"])
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_offers_status", "offers", ["status"])
    op.create_table(
        "cover_letters",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("application_id", sa.BigInteger, nullable=False),
        sa.Column("locale", sa.Text, nullable=False),
        sa.Column("subject", sa.Text),
        sa.Column("body_text", sa.Text, nullable=False),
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
            ["application_id"],
            ["applications.id"],
            name="fk_cover_letters_application_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("application_id", name="uq_cover_letters_application_id"),
    )
    op.create_table(
        "technical_skills",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("name_key", sa.Text, nullable=False),
        sa.Column("group", sa.Text, nullable=False),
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
        sa.UniqueConstraint("name_key", name="uq_technical_skills_name_key"),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
    )
    op.create_table(
        "filter_presets",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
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
        sa.UniqueConstraint("name", name="uq_filter_presets_name"),
    )
    # migration-lint: allow table is new and empty — non-concurrent is safe
    op.create_index("ix_technical_skills_group", "technical_skills", ["group"])


def downgrade() -> None:
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("filter_presets")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("jobs", "tags")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_technical_skills_group", table_name="technical_skills")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("technical_skills")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("cover_letters")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("uq_application_contacts_primary", table_name="application_contacts")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_application_contacts_contact_id", table_name="application_contacts")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("application_contacts")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("contacts")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_offers_status", table_name="offers")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_offers_application_id", table_name="offers")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("offers")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_applications_follow_up_at", table_name="applications")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("applications", "updated_at")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("applications", "tags")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_column("applications", "follow_up_at")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interviews_application_id", table_name="interviews")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_interviews_scheduled_at", table_name="interviews")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("interviews")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_index("ix_application_events_application_created", table_name="application_events")
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    op.drop_table("application_events")
