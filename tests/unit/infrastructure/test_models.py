"""ORM metadata invariants: timezone-aware datetimes, index-covered FKs."""

from __future__ import annotations

from collections.abc import Iterable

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


def _covered_columns(indexes: Iterable[SchemaIndex], constraints: Iterable[object]) -> set[str]:
    covered = {index.columns[0].name for index in indexes if not _is_partial(index)}
    for constraint in constraints:
        if isinstance(constraint, sa.UniqueConstraint) and constraint.columns:
            covered.add(constraint.columns[0].name)
    return covered


def _is_uncovered_fk(column: sa.Column[object], covered: set[str]) -> bool:
    if not column.foreign_keys:
        return False
    return not (column.primary_key or column.unique or column.name in covered)


def _unindexed_fk_violations(metadata: sa.MetaData) -> list[str]:
    """FK columns lacking a covering access path (PK/unique/leading index)."""
    violations: list[str] = []
    for table in metadata.tables.values():
        covered = _covered_columns(table.indexes, table.constraints)
        violations.extend(
            f"{table.name}.{column.name}"
            for column in table.columns
            if _is_uncovered_fk(column, covered)
        )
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
