"""Deterministic export serialization for applications.

Pure stdlib (``csv``, ``io``, ``json``) — no clock, no randomness. CSV uses
the RFC 4180 ``excel`` dialect (``\\r\\n`` line endings, minimal quoting) with
a UTF-8 BOM so Excel opens it correctly. See
``docs/adr/0023-application-export.md``.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import date, datetime

EXPORT_MAX_ROWS = 10_000

CSV_BOM = "\ufeff"

CSV_COLUMNS: tuple[str, ...] = (
    "application_id",
    "job_id",
    "portfolio_id",
    "status",
    "title",
    "company",
    "location",
    "url",
    "source",
    "applied_at",
    "follow_up_at",
    "tags",
    "notes",
    "status_changed_at",
    "created_at",
    "updated_at",
)


@dataclass(frozen=True, slots=True)
class ApplicationExportRow:
    """Flat export row: application fields joined with its job's fields."""

    application_id: int
    job_id: int
    portfolio_id: int
    status: str
    title: str
    company: str
    location: str
    url: str
    source: str
    applied_at: date | None
    follow_up_at: datetime | None
    tags: tuple[str, ...]
    notes: str | None
    status_changed_at: datetime
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ExportResult:
    """Export payload plus truncation flag (``total`` exceeded the cap)."""

    rows: tuple[ApplicationExportRow, ...]
    truncated: bool


def _fmt_date(value: date | None) -> str:
    return "" if value is None else value.isoformat()


def _fmt_dt(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.isoformat().replace("+00:00", "Z")


def _fmt_dt_required(value: datetime) -> str:
    return _fmt_dt(value)


def row_to_csv_values(row: ApplicationExportRow) -> list[str]:
    """Serialize one row to CSV cell values in ``CSV_COLUMNS`` order."""
    return [
        str(row.application_id),
        str(row.job_id),
        str(row.portfolio_id),
        row.status,
        row.title,
        row.company,
        row.location,
        row.url,
        row.source,
        _fmt_date(row.applied_at),
        _fmt_dt(row.follow_up_at),
        ",".join(row.tags),
        row.notes or "",
        _fmt_dt_required(row.status_changed_at),
        _fmt_dt_required(row.created_at),
        _fmt_dt_required(row.updated_at),
    ]


def applications_to_csv(rows: tuple[ApplicationExportRow, ...]) -> str:
    """Serialize rows to an RFC 4180 CSV document with a UTF-8 BOM."""
    buffer = io.StringIO()
    buffer.write(CSV_BOM)
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow(row_to_csv_values(row))
    return buffer.getvalue()


def row_to_json(row: ApplicationExportRow) -> dict[str, object]:
    """Serialize one row to a JSON-friendly dict keyed by ``CSV_COLUMNS``."""
    values = row_to_csv_values(row)
    return {column: value for column, value in zip(CSV_COLUMNS, values, strict=True)}


def applications_to_json(rows: tuple[ApplicationExportRow, ...]) -> str:
    """Serialize rows to a deterministic JSON array document."""
    return json.dumps(
        [row_to_json(row) for row in rows],
        ensure_ascii=False,
        separators=(",", ":"),
    )
