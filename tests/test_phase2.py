import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.rag import RagApp
from telemetry import metrics
from telemetry.otel_setup import OtelTracer, setup_tracing
from telemetry.span_builder import ListExporter, Tracer


def make_otel():
    mem = InMemorySpanExporter()
    provider = setup_tracing(exporter=mem, batch=False)  # Simple: export immediately
    return OtelTracer(provider), mem


def test_sdk_trace_has_four_linked_spans():
    t, mem = make_otel()
    RagApp(t).answer("refund please", tenant_id="acme", feature="support-bot")
    spans = mem.get_finished_spans()
    assert len({s.context.trace_id for s in spans}) == 1
    by_name = {s.name: s for s in spans}
    assert {"rag.request", "rag.retrieve", "rag.rerank", "chat fake-small"} <= set(by_name)
    root = by_name["rag.request"]
    assert root.parent is None
    for child in ("rag.retrieve", "rag.rerank", "chat fake-small"):
        assert by_name[child].parent.span_id == root.context.span_id


def test_sdk_matches_hand_built_spans():
    """Phase 1 and Phase 2 must describe a request the same way."""
    t_otel, mem = make_otel()
    ex = ListExporter()
    t_hand = Tracer(exporters=[ex])
    RagApp(t_otel, seed=1).answer("refund", tenant_id="acme", feature="f")
    RagApp(t_hand, seed=1).answer("refund", tenant_id="acme", feature="f")

    sdk = {s.name: set(s.attributes) for s in mem.get_finished_spans()}
    hand = {s.name: set(s.attributes) for s in ex.spans}
    assert sdk == hand  # same span names, same attribute keys


def test_sdk_ids_are_otel_widths():
    t, mem = make_otel()
    RagApp(t).answer("refund", tenant_id="a", feature="f")
    s = mem.get_finished_spans()[0]
    assert len(format(s.context.trace_id, "032x")) == 32
    assert len(format(s.context.span_id, "016x")) == 16


def test_error_marks_span_and_sets_error_type():
    t, mem = make_otel()
    with pytest.raises(TimeoutError):
        RagApp(t).answer("refund", tenant_id="a", feature="f", error_rate=1.0)
    gen = next(s for s in mem.get_finished_spans() if s.name.startswith("chat"))
    assert gen.status.status_code.name == "ERROR"
    assert gen.attributes["error.type"] == "TimeoutError"


def test_metrics_processor_feeds_prometheus_counters():
    t, _ = make_otel()
    before = metrics.COST.value(tenant="sdk-t", feature="sdk-f")
    RagApp(t).answer("refund", tenant_id="sdk-t", feature="sdk-f")
    assert metrics.COST.value(tenant="sdk-t", feature="sdk-f") > before
    with pytest.raises(TimeoutError):
        RagApp(t).answer("refund", tenant_id="sdk-t", feature="sdk-f", error_rate=1.0)
    assert metrics.ERRORS.value(tenant="sdk-t", feature="sdk-f") == 1
