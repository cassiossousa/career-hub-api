"""ORM metadata invariants: timezone-aware datetimes, index-covered FKs."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import DateTime
from sqlalchemy.sql.schema import Index as SchemaIndex

from job_tracker_api.infrastructure import models  # noqa: F401 - registers metadata
from job_tracker_api.infrastructure.database import Base


def test_all_datetime_columns_are_timezone_aware() -> None:
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, DateTime):
                assert (
                    column.type.timezone is True
                ), f"{table.name}.{column.name} must use DateTime(timezone=True)"


def _is_partial(index: SchemaIndex) -> bool:
    return "where" in index.dialect_options.get("postgresql", {})


def _unindexed_fk_violations(metadata: sa.MetaData) -> list[str]:
    """FK columns lacking a covering access path (PK/unique/leading index)."""
    violations: list[str] = []
    for table in metadata.tables.values():
        covered = {index.columns[0].name for index in table.indexes if not _is_partial(index)}
        for constraint in table.constraints:
            if isinstance(constraint, sa.UniqueConstraint) and constraint.columns:
                covered.add(constraint.columns[0].name)
        for column in table.columns:
            if not column.foreign_keys:
                continue
            if column.primary_key or column.unique or column.name in covered:
                continue
            violations.append(f"{table.name}.{column.name}")
    return violations


def test_every_foreign_key_column_is_index_covered() -> None:
    # Joins/cascade checks on an unindexed FK degenerate to sequential scans
    # as tables grow — the deterministic core of pghero/dexter's
    # missing-index finding (ADR 0028).
    assert _unindexed_fk_violations(Base.metadata) == []


def test_unindexed_fk_column_is_detected() -> None:
    # Falsification: a synthetic table with an unindexed FK must be flagged.
    parent = sa.Table("parent_t", Base.metadata, sa.Column("id", sa.Integer, primary_key=True))
    child = sa.Table(
        "child_t",
        Base.metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("parent_id", sa.Integer, sa.ForeignKey("parent_t.id")),
    )
    try:
        assert "child_t.parent_id" in _unindexed_fk_violations(Base.metadata)
    finally:
        Base.metadata.remove(child)
        Base.metadata.remove(parent)
