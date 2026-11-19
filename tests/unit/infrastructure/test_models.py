"""ORM metadata invariants: every datetime column must be timezone-aware."""

from __future__ import annotations

from sqlalchemy import DateTime

from job_tracker_api.infrastructure import models  # noqa: F401 - registers metadata
from job_tracker_api.infrastructure.database import Base


def test_all_datetime_columns_are_timezone_aware() -> None:
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if isinstance(column.type, DateTime):
                assert (
                    column.type.timezone is True
                ), f"{table.name}.{column.name} must use DateTime(timezone=True)"
