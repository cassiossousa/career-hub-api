"""Domain tests for deterministic application export serialization."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, date, datetime
from typing import TypedDict, Unpack

from job_tracker_api.domain.export import (
    CSV_BOM,
    CSV_COLUMNS,
    ApplicationExportRow,
    applications_to_csv,
    applications_to_json,
    row_to_csv_values,
)

NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


class RowOverrides(TypedDict, total=False):
    application_id: int
    title: str
    applied_at: date | None
    follow_up_at: datetime | None
    tags: tuple[str, ...]
    notes: str | None


def _row(**overrides: Unpack[RowOverrides]) -> ApplicationExportRow:
    return ApplicationExportRow(
        application_id=overrides.get("application_id", 7),
        job_id=3,
        portfolio_id=1,
        status="applied",
        title=overrides.get("title", "Backend Dev"),
        company="Acme",
        location="Salvador",
        url="https://example.com/j/3",
        source="gupy",
        applied_at=overrides.get("applied_at", date(2026, 1, 10)),
        follow_up_at=overrides.get("follow_up_at", NOW),
        tags=overrides.get("tags", ("remote", "priority")),
        notes=overrides.get("notes", 'line one\nline "two", with comma'),
        status_changed_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


def test_csv_has_bom_header_and_crlf() -> None:
    output = applications_to_csv((_row(),))
    assert output.startswith(CSV_BOM)
    lines = output.split("\r\n")
    assert lines[0] == CSV_BOM + ",".join(CSV_COLUMNS)
    assert lines[1].startswith("7,3,1,applied")


def test_csv_escapes_quotes_commas_and_newlines() -> None:
    output = applications_to_csv((_row(),))
    parsed = list(csv.reader(io.StringIO(output.lstrip(CSV_BOM))))
    assert len(parsed) == 2
    notes_index = CSV_COLUMNS.index("notes")
    assert parsed[1][notes_index] == 'line one\nline "two", with comma'


def test_csv_datetime_format_is_zulu() -> None:
    values = row_to_csv_values(_row())
    assert values[CSV_COLUMNS.index("follow_up_at")] == "2026-01-15T12:00:00Z"
    assert values[CSV_COLUMNS.index("created_at")] == "2026-01-15T12:00:00Z"


def test_csv_none_fields_are_empty() -> None:
    values = row_to_csv_values(_row(applied_at=None, follow_up_at=None, notes=None))
    assert values[CSV_COLUMNS.index("applied_at")] == ""
    assert values[CSV_COLUMNS.index("follow_up_at")] == ""
    assert values[CSV_COLUMNS.index("notes")] == ""


def test_csv_is_deterministic() -> None:
    rows = (_row(), _row(application_id=8, title="Other"))
    assert applications_to_csv(rows) == applications_to_csv(rows)


def test_json_is_array_of_flat_objects() -> None:
    output = applications_to_json((_row(),))
    data = json.loads(output)
    assert isinstance(data, list)
    assert len(data) == 1
    row = data[0]
    assert row["application_id"] == "7"
    assert row["status"] == "applied"
    assert row["tags"] == "remote,priority"
    assert row["follow_up_at"] == "2026-01-15T12:00:00Z"


def test_json_is_deterministic() -> None:
    rows = (_row(), _row(application_id=9))
    assert applications_to_json(rows) == applications_to_json(rows)
