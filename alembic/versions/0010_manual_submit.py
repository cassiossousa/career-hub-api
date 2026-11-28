"""Manual-submit failsafe: retire the ``submitting`` apply-run status.

Automated ATS submission is removed (ADR 0032): approved runs now wait
for the human to submit on the employer site and record it via the
``mark_submitted`` review action. Rows caught mid-``submitting`` park at
``needs_human`` so they can be edited, re-approved, and marked submitted
by hand. The active-run partial index drops ``submitting`` from its
predicate to match the model.

Revision ID: 0010_manual_submit
Revises: 0009_apply_runs
Create Date: 2026-11-27 00:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0010_manual_submit"
down_revision = "0009_apply_runs"
branch_labels = None
depends_on = None


def _predicate(statuses: tuple[str, ...]) -> str:
    quoted = ",".join(f"'{status}'" for status in statuses)
    return f"status IN ({quoted})"


_ACTIVE_PREDICATE = _predicate(
    ("queued", "inspecting", "ready_for_review", "approved", "needs_human")
)
_LEGACY_ACTIVE_PREDICATE = _predicate(
    ("queued", "inspecting", "ready_for_review", "approved", "submitting", "needs_human")
)


def upgrade() -> None:
    # migration-lint: allow one-shot data fix — apply_runs is a new, small table
    op.execute(
        sa.text(
            "UPDATE apply_runs SET status = 'needs_human', "
            "error = concat_ws(' | ', NULLIF(error, ''), "
            "'auto-submit removed; submit manually and mark submitted') "
            "WHERE status = 'submitting'"
        )
    )
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.drop_index("uq_apply_runs_active_application", table_name="apply_runs")
    # migration-lint: allow non-concurrent index — apply_runs is small; brief lock is acceptable
    op.create_index(
        "uq_apply_runs_active_application",
        "apply_runs",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text(_ACTIVE_PREDICATE),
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
        postgresql_where=sa.text(_LEGACY_ACTIVE_PREDICATE),
    )
    # migration-lint: allow downgrade path — only used for local resets/teardowns
    # 'submitting' rows are not restored: the status no longer exists.
