"""Deterministic application export: CSV (RFC 4180) or JSON."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from job_tracker_api.api.dependencies import get_export_service, require_api_key
from job_tracker_api.api.query_params import ApplicationFiltersDep
from job_tracker_api.api.schemas import error_response_docs
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.domain.export import (
    applications_to_csv,
    applications_to_json,
)
from job_tracker_api.services.export import ExportService

router = APIRouter(dependencies=[Depends(require_api_key)], route_class=SessionCommitRoute)

ExportServiceDep = Annotated[ExportService, Depends(get_export_service)]
ExportFormat = Literal["csv", "json"]


def _filename(suffix: str) -> str:
    # Wall-clock date is presentation metadata (download filename), not
    # persisted domain data — deterministic content is unaffected.
    return f"applications-{datetime.now(UTC).date().isoformat()}.{suffix}"


@router.get(
    "/api/export/applications",
    responses={
        200: {
            "description": "Export payload; `text/csv` for format=csv, "
            "`application/json` for format=json",
            "content": {
                "text/csv": {"schema": {"type": "string"}},
                "application/json": {"schema": {"type": "array", "items": {"type": "object"}}},
            },
        },
        **error_response_docs(401, 422, 500),
    },
)
def export_applications(
    service: ExportServiceDep,
    filters: ApplicationFiltersDep,
    export_format: Annotated[ExportFormat, Query(alias="format")] = "csv",
) -> Response:
    result = service.export_applications(filters=filters)
    headers = {"X-Export-Truncated": "true"} if result.truncated else {}
    if export_format == "json":
        return Response(
            content=applications_to_json(result.rows),
            media_type="application/json",
            headers={
                **headers,
                "Content-Disposition": f'attachment; filename="{_filename("json")}"',
            },
        )
    return Response(
        content=applications_to_csv(result.rows).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            **headers,
            "Content-Disposition": f'attachment; filename="{_filename("csv")}"',
        },
    )
