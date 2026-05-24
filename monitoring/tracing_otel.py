"""OpenTelemetry setup — instruments FastAPI, Redis, and SQLAlchemy.

Traces are exported via OTLP gRPC when OTEL_EXPORTER_OTLP_ENDPOINT is set.
Falls back to a no-op tracer if the endpoint is not configured, so the app
starts cleanly in environments without an OTel collector.

Compatible collectors: Jaeger, Tempo (Grafana), OpenTelemetry Collector.
"""
from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)


def setup_otel(app=None) -> None:
    """Configure and activate OpenTelemetry. Safe to call at startup."""
    from configs.settings import get_settings
    settings = get_settings()

    if not settings.otel_exporter_otlp_endpoint:
        logger.info("otel.disabled", reason="OTEL_EXPORTER_OTLP_ENDPOINT not set")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        resource = Resource.create({SERVICE_NAME: "agent-platform"})
        provider = TracerProvider(resource=resource)

        exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        # Instrument FastAPI
        if app is not None:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
            FastAPIInstrumentor.instrument_app(app)

        # Instrument Redis
        try:
            from opentelemetry.instrumentation.redis import RedisInstrumentor
            RedisInstrumentor().instrument()
        except ImportError:
            pass

        # Instrument SQLAlchemy
        try:
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
            from db.session import get_engine
            SQLAlchemyInstrumentor().instrument(engine=get_engine().sync_engine)
        except (ImportError, Exception):
            pass

        logger.info(
            "otel.enabled",
            endpoint=settings.otel_exporter_otlp_endpoint,
            service="agent-platform",
        )

    except ImportError as exc:
        logger.warning(
            "otel.packages_missing",
            error=str(exc),
            hint="pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-grpc "
                 "opentelemetry-instrumentation-fastapi opentelemetry-instrumentation-redis "
                 "opentelemetry-instrumentation-sqlalchemy",
        )


def get_tracer(name: str = "agent-platform"):
    """Return a tracer for manual span creation."""
    from opentelemetry import trace
    return trace.get_tracer(name)
