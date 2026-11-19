"""Unit tests for custom SQLAlchemy column types."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.dialects.postgresql.base import PGDialect

from job_tracker_api.infrastructure.types import UtcDateTime

_DIALECT = PGDialect()  # type: ignore[no-untyped-call]  # sqlalchemy dialect ctor is untyped
_NAIVE = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC).replace(tzinfo=None)


def test_bind_rejects_naive_datetime() -> None:
    column = UtcDateTime()
    with pytest.raises(ValueError, match="timezone-aware"):
        column.process_bind_param(_NAIVE, _DIALECT)


def test_bind_accepts_aware_datetime() -> None:
    column = UtcDateTime()
    value = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert column.process_bind_param(value, _DIALECT) == value


def test_bind_accepts_none() -> None:
    column = UtcDateTime()
    assert column.process_bind_param(None, _DIALECT) is None


def test_result_value_passthrough() -> None:
    column = UtcDateTime()
    value = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert column.process_result_value(value, _DIALECT) == value
    assert column.process_result_value(None, _DIALECT) is None


def test_result_value_naive_returned_unchanged() -> None:
    """Result-side naive datetimes come from the DB driver, not user input."""
    column = UtcDateTime()
    naive = _NAIVE
    assert column.process_result_value(naive, _DIALECT) == naive
    assert naive.tzinfo is None


def test_column_metadata() -> None:
    column = UtcDateTime()
    assert column.impl.timezone is True
    assert column.cache_ok is True
