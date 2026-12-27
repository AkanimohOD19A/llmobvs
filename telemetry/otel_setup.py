"""Phase 2: the real OpenTelemetry SDK behind the SAME interface as Phase 1.

`OtelTracer` exposes start_span() / genai_chat_span() like telemetry.span_builder.Tracer,
so app/rag.py runs unchanged. Compare this file with span_builder.py to see what the
SDK does for you: ids, context propagation, timing, status, export batching.

Export target is chosen by environment, so the same code works locally and in Docker:
  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318   -> send to a Collector (Phase 3)
  (unset)                                              -> no network export
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from typing import Any, Iterator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanProcessor,
)
from opentelemetry.trace import Status, StatusCode

from telemetry.metrics import metrics_hook


class _MetricsShim:
    """Gives a finished SDK span the 3 fields telemetry.metrics.metrics_hook reads."""

    def __init__(self, span: ReadableSpan):
        self.attributes = dict(span.attributes or {})
        self.duration_s = ((span.end_time or 0) - (span.start_time or 0)) / 1e9
        self.status = "ERROR" if span.status.status_code == StatusCode.ERROR else "OK"


class MetricsSpanProcessor(SpanProcessor):
    """Turns finished spans into Prometheus metrics, like Tracer.on_end did in Phase 1."""

    def on_end(self, span: ReadableSpan) -> None:
        metrics_hook(_MetricsShim(span))


class SpanHandle:
    """Thin wrapper so app code can keep calling .set(...) / .set_attr(...)."""

    def __init__(self, span: trace.Span):
        self._span = span
        self.attributes_written: dict[str, Any] = {}

    @property
    def trace_id(self) -> str:
        """32-char hex, the same form ClickHouse stores in otel_traces.TraceId."""
        return format(self._span.get_span_context().trace_id, "032x")

    def set(self, **attrs: Any) -> None:
        for k, v in attrs.items():
            self.set_attr(k.replace("__", "."), v)

    def set_attr(self, key: str, value: Any) -> None:
        self._span.set_attribute(key, value)
        self.attributes_written[key] = value


def setup_tracing(
    service_name: str = "rag-app",
    exporter: SpanExporter | None = None,
    batch: bool = True,
) -> TracerProvider:
    """Build a TracerProvider. Pass an exporter (e.g. InMemorySpanExporter) or use env."""
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(MetricsSpanProcessor())

    if exporter is None and os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        # Imported lazily so Phase 2 works without the OTLP package installed.
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter()  # reads endpoint from env
    if exporter is not None:
        proc = BatchSpanProcessor(exporter) if batch else SimpleSpanProcessor(exporter)
        provider.add_span_processor(proc)
    return provider


class OtelTracer:
    def __init__(self, provider: TracerProvider, time_offset_ns: int = 0):
        self.provider = provider
        # Backfill: stamp spans this many ns in the past (durations are unchanged).
        self.time_offset_ns = time_offset_ns
        # Use the provider's own tracer: no global state, easy to test.
        self._tracer = provider.get_tracer("llm-observability", "0.2.0")

    @contextmanager
    def start_span(self, name: str, **attrs: Any) -> Iterator[SpanHandle]:
        clean = {k.replace("__", "."): v for k, v in attrs.items()}
        # Manual lifecycle (instead of start_as_current_span) so start/end times can be
        # shifted for backfill. We record the exception and set ERROR status ourselves.
        sdk_span = self._tracer.start_span(
            name, attributes=clean, start_time=time.time_ns() - self.time_offset_ns)
        handle = SpanHandle(sdk_span)
        with trace.use_span(sdk_span, end_on_exit=False, record_exception=False,
                            set_status_on_exception=False):
            try:
                yield handle
            except Exception as exc:
                sdk_span.set_attribute("error.type", type(exc).__name__)
                sdk_span.record_exception(exc)
                sdk_span.set_status(Status(StatusCode.ERROR, str(exc)))
                raise
            finally:
                sdk_span.end(end_time=time.time_ns() - self.time_offset_ns)

    @contextmanager
    def genai_chat_span(self, *, provider: str, model: str, tenant_id: str,
                        feature: str, prompt_version: str) -> Iterator[SpanHandle]:
        with self.start_span(
            f"chat {model}",
            **{
                "gen_ai__operation__name": "chat",
                "gen_ai__provider__name": provider,
                "gen_ai__request__model": model,
                "app__tenant_id": tenant_id,
                "app__feature": feature,
                "app__prompt_version": prompt_version,
            },
        ) as span:
            yield span

    def flush(self) -> None:
        self.provider.force_flush()

    def shutdown(self) -> None:
        self.provider.shutdown()
