"""Shared savepoint-flush helper translating IntegrityError to domain errors."""

from __future__ import annotations

from psycopg.errors import CheckViolation, UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from job_tracker_api.domain.validation import DomainValidationError, DuplicateJobError


def flush_translating_errors(
    session: Session,
    *,
    duplicate_message: str | None = None,
    constraint_message: str | None = None,
) -> None:
    """Flush inside a savepoint; map IntegrityError to domain errors.

    ``duplicate_message`` maps UniqueViolation, ``constraint_message`` maps
    CheckViolation; unlisted violations propagate unchanged.
    """
    try:
        with session.begin_nested():
            session.flush()
    except IntegrityError as exc:
        if duplicate_message is not None and isinstance(exc.orig, UniqueViolation):
            raise DuplicateJobError(duplicate_message) from exc
        if constraint_message is not None and isinstance(exc.orig, CheckViolation):
            raise DomainValidationError(constraint_message) from exc
        raise
