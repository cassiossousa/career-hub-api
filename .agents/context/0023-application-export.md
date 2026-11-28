# ADR 0023 — Application export (CSV/JSON)

## Status

Accepted (2026-11).

## Context

The career-hub frontend needs a way to take the tracked pipeline
offline — spreadsheet analysis, backup, sharing with a mentor. Prior
art: every job-tracker/ATS (Greenhouse, Lever, LinkedIn Jobs) offers
CSV export of the pipeline; JSON export is the API-native companion.

## Decision

- `GET /api/export/applications?format=csv|json` reuses the exact
  `ApplicationFilter` surface of `GET /api/applications`
  (`status`, `jobId`, `tag`, `followUp`) — no new filter semantics.
- Rows are applications **joined with their job's** display fields
  (title, company, location, url, source) so the export is useful
  without a second lookup. The join is a batched `JobRepository.get_many`
  (one extra query, no N+1).
- **Hard cap:** `EXPORT_MAX_ROWS = 10_000`. The service fetches at most
  the cap; when the filtered `total` exceeds the returned rows it sets
  `truncated`, surfaced as the `X-Export-Truncated: true` response
  header on both formats.
- **CSV** is RFC 4180 (`excel` dialect, CRLF, minimal quoting) with a
  UTF-8 BOM so Excel renders it correctly; tags are comma-joined inside
  the quoted cell. **JSON** is a flat array of objects with the same
  column keys — deterministic key order, no envelope.
- Serialization lives in `domain/export.py` (pure stdlib: `csv`, `io`,
  `json`) — no clock, no randomness; identical rows always produce
  byte-identical output. The `Content-Disposition` filename carries the
  wall-clock date (`applications-YYYY-MM-DD.{csv,json}`) — presentation
  metadata only, never persisted or matched on.
- `format` defaults to `csv`; `Content-Type` is `text/csv; charset=utf-8`
  or `application/json`; both are `attachment` downloads.

## Consequences

- Export is read-only and shares the request transaction — no new
  tables, no migration.
- Job-level filters (level/area/source) are NOT accepted here; the
  export filters on application fields only, matching
  `GET /api/applications`. If the FE needs job-dimension slicing it can
  filter client-side after export or we extend `ApplicationFilter`
  later.
- A future `GET /api/export/jobs` can reuse `domain/export.py`'s
  pattern; deliberately not built now (YAGNI).
