"""Browser-extension fill states: extend the active-run partial index.

The Almost Apply extension drives the employer's form in the user's own
browser (ADR 0039): ``awaiting_fill`` waits for the extension to claim,
``filling`` is an in-flight fill, and ``filled`` means the form is
complete up to — never including — the submit button. All three block
enqueueing a new run for the application, so the partial unique index
predicate gains them. Status is a free-text column (no CHECK), so only
the index changes.

Revision ID: 0012_apply_fill
Revises: 0011_skill_groups
Create Date: 2026-12-05 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0012_apply_fill"
down_revision = "0011_skill_groups"
branch_labels = None
depends_on = None


def _predicate(statuses: tuple[str, ...]) -> str:
    quoted = ",".join(f"'{status}'" for status in statuses)
    return f"status IN ({quoted})"


_NEW_ACTIVE = _predicate(
    (
        "queued",
        "inspecting",
        "ready_for_review",
        "approved",
        "awaiting_fill",
        "filling",
        "filled",
        "needs_human",
    )
)
_LEGACY_ACTIVE = _predicate(("queued", "inspecting", "ready_for_review", "approved", "needs_human"))


def upgrade() -> None:
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.drop_index("uq_apply_runs_active_application", table_name="apply_runs")
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.create_index(
        "uq_apply_runs_active_application",
        "apply_runs",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text(_NEW_ACTIVE),
    )


def downgrade() -> None:
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.drop_index("uq_apply_runs_active_application", table_name="apply_runs")
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.create_index(
        "uq_apply_runs_active_application",
        "apply_runs",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text(_LEGACY_ACTIVE),
    )
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    # 'awaiting_fill'/'filling'/'filled' rows are not migrated back: the
    # narrower predicate simply stops covering them.
