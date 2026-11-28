"""Custom SQLAlchemy column types enforcing invariants at the ORM boundary.

Adopter evidence: .agents/context/0009-toolkit-evidence-matrix.md (TypeDecorator row).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime
from sqlalchemy.engine.interfaces import Dialect
from sqlalchemy.types import TypeDecorator


class UtcDateTime(TypeDecorator[datetime]):
    """Timezone-aware datetime column.

    Rejects naive datetimes at bind time so a Python-side ``datetime.utcnow()``
    style bug fails loudly instead of silently storing ambiguous timestamps.
    Postgres returns ``timestamptz`` values already tz-aware.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self,
        value: datetime | None,
        _dialect: Dialect,
    ) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("UtcDateTime requires a timezone-aware datetime")
        return value

    def process_result_value(
        self,
        value: datetime | None,
        _dialect: Dialect,
    ) -> datetime | None:
        return value
