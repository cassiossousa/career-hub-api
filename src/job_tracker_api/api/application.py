"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from job_tracker_api.api import errors, middleware
from job_tracker_api.api.routes import (
    application_contacts,
    applications,
    apply_runs,
    contacts,
    cover_letters,
    export,
    facts,
    filter_presets,
    github,
    health,
    ingestion,
    interviews,
    job_annotations,
    jobs,
    matching,
    offers,
    portfolio,
    resume_tailoring,
    resumes,
    salary_benchmark,
    skills,
    touchpoints,
)
from job_tracker_api.infrastructure.config import Settings, get_settings
from job_tracker_api.infrastructure.database import build_session_factory
from job_tracker_api.infrastructure.logging import configure_logging
from job_tracker_api.infrastructure.telemetry import configure_telemetry
from job_tracker_api.services.factory import build_github_projects_service

# Middleware order, docs gating, and error envelope: .agents/context/0007-api-design-contract.md


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    app.state.engine.dispose()


def _add_middleware(app: FastAPI, resolved: Settings) -> None:
    app.add_middleware(middleware.MaxBodySizeMiddleware)
    app.add_middleware(middleware.SecurityHeadersMiddleware, settings=resolved)
    app.add_middleware(middleware.RequestContextMiddleware)

    origins = resolved.allowed_origins
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
            allow_credentials=False,
            max_age=600,
        )


def _include_routers(app: FastAPI) -> None:
    app.include_router(health.router)
    app.include_router(jobs.router)
    app.include_router(job_annotations.router)
    app.include_router(applications.router)
    app.include_router(portfolio.router)
    app.include_router(portfolio.public_router)
    app.include_router(resumes.router)
    app.include_router(resume_tailoring.router)
    app.include_router(matching.router)
    app.include_router(salary_benchmark.router)
    app.include_router(touchpoints.router)
    app.include_router(interviews.router)
    app.include_router(contacts.router)
    app.include_router(application_contacts.router)
    app.include_router(offers.router)
    app.include_router(cover_letters.router)
    app.include_router(skills.router)
    app.include_router(filter_presets.router)
    app.include_router(export.router)
    app.include_router(facts.router)
    app.include_router(apply_runs.router)
    app.include_router(ingestion.router)
    app.include_router(github.router)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    engine, session_factory = build_session_factory(resolved)

    app = FastAPI(
        title="career-hub-api",
        version="0.1.0",
        docs_url="/docs" if resolved.docs_enabled else None,
        redoc_url="/redoc" if resolved.docs_enabled else None,
        openapi_url="/openapi.json" if resolved.docs_enabled else None,
        lifespan=_lifespan,
        # ApiModel's wildcard field_serializer has an ``-> object`` return
        # annotation, which pydantic uses as the serialization JSON schema for
        # every field — every response property degrades to ``{}``.
        # Validation-mode schemas are identical on the wire, so share one
        # schema per model — keeps openapi.json fully typed for codegen.
        separate_input_output_schemas=False,
    )
    app.state.settings = resolved
    app.state.engine = engine
    app.state.session_factory = session_factory
    # App-scoped so the GitHub feed's TTL cache survives across requests.
    app.state.github_projects_service = build_github_projects_service(resolved)

    configure_logging()
    configure_telemetry(app, engine, resolved)
    errors.register_exception_handlers(app)
    _add_middleware(app, resolved)
    _include_routers(app)
    return app
