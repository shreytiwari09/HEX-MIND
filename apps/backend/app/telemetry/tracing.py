"""OpenTelemetry setup. The TelemetryHub's LangGraph handler opens spans for graph agents, model
calls and tool calls on the global tracer provider.

Spans are exported to a collector when `HEXMIND_OTLP_ENDPOINT` is set (e.g. the Jaeger in
docker-compose.yml: `docker compose --profile observability up -d`), and always kept in the database
(`trace_spans`, telemetry/span_store.py) so the app can show traces with no collector at all.
"""

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import Settings
from app.db.session import sqlite_path

_provider: TracerProvider | None = None


def setup_tracing(settings: Settings) -> TracerProvider:
    """Install the global tracer provider once per process (OTel allows a single one)."""
    global _provider
    if _provider is None:
        current = trace.get_tracer_provider()
        if isinstance(current, TracerProvider):  # already set, e.g. by tests
            _provider = current
        else:
            _provider = TracerProvider(resource=Resource.create({"service.name": "hexmind"}))
            trace.set_tracer_provider(_provider)
        database_file = sqlite_path(settings.database_url)
        if settings.store_traces and database_file is not None:
            from app.telemetry.span_store import SqliteSpanProcessor

            add_span_processor(SqliteSpanProcessor(database_file))
        if settings.otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_endpoint))
            )
    return _provider


def add_span_processor(processor: SpanProcessor) -> None:
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        provider.add_span_processor(processor)
