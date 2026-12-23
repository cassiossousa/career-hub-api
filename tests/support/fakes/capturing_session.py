"""Capturing SQLAlchemy session for repository statement-shape specs.

``execute`` records statements and returns a non-``CursorResult`` so
helpers take their ``return 0`` path; specs assert on the compiled SQL
instead of a live database.
"""

from __future__ import annotations

from typing import cast

from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Update


class _NotACursor:
    pass


class CapturingSession:
    def __init__(self) -> None:
        self.statements: list[object] = []

    def execute(self, statement: object) -> _NotACursor:
        self.statements.append(statement)
        return _NotACursor()


def capturing_session() -> tuple[Session, CapturingSession]:
    inner = CapturingSession()
    return cast(Session, inner), inner


def compiled_statement(inner: CapturingSession) -> tuple[str, dict[str, object]]:
    assert len(inner.statements) == 1
    statement = inner.statements[0]
    assert isinstance(statement, Update)
    compiled = statement.compile()
    return str(compiled), dict(compiled.params)
