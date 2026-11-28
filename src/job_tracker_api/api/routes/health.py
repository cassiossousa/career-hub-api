"""Public liveness + deep-readiness endpoints."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from job_tracker_api.api.schemas import ErrorResponse, HealthResponse
from job_tracker_api.api.session_route import SessionCommitRoute
from job_tracker_api.infrastructure import database as db_infra

logger = logging.getLogger(__name__)

router = APIRouter(route_class=SessionCommitRoute)


@router.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", timestamp=datetime.now(UTC))


@router.get(
    "/api/readyz",
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Database unreachable",
        }
    },
)
def readyz(request: Request) -> JSONResponse:
    """Deep readiness: 503 when the database cannot serve queries.

    `/api/health` stays a cheap liveness probe; orchestrators and load balancers
    should gate traffic on this endpoint instead.
    """
    factory: db_infra.SessionFactory = request.app.state.session_factory
    try:
        db_infra.assert_database_ready(factory)
        db_infra.assert_schema_at_head(factory)
    except Exception:
        logger.warning(
            "readiness check failed: database unreachable or schema behind head",
            exc_info=True,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "unavailable", "timestamp": datetime.now(UTC).isoformat()},
        )
    return JSONResponse(content={"status": "ready", "timestamp": datetime.now(UTC).isoformat()})
