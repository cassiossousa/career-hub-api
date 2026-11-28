"""Optional OpenTelemetry instrumentation.

No-op unless ``OTEL_EXPORTER_OTLP_ENDPOINT`` is configured, so local dev,
tests, and CI pay zero tracing cost. Adopter evidence:
.agents/context/0009-toolkit-evidence-matrix.md (OpenTelemetry row).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.engine import Engine

if TYPE_CHECKING:
    from fastapi import FastAPI

from job_tracker_api.infrastructure.config import Settings


def configure_telemetry(app: FastAPI, engine: Engine, settings: Settings) -> None:
    """Instrument FastAPI + SQLAlchemy when an OTLP endpoint is configured."""
    if not settings.otel_exporter_otlp_endpoint:
        return

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
    )
    trace.set_tracer_provider(provider)

    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    FastAPIInstrumentor.instrument_app(app)
    SQLAlchemyInstrumentor().instrument(engine=engine)
