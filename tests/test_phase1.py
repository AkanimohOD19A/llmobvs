import re

import pytest

from app.rag import RagApp, cost_usd
from telemetry import metrics
from telemetry.span_builder import ListExporter, Tracer


def make():
    ex = ListExporter()
    return Tracer(exporters=[ex]), ex


def test_ids_are_otel_shaped():
    t, ex = make()
    with t.start_span("x"):
        pass
    s = ex.spans[0]
    assert re.fullmatch(r"[0-9a-f]{32}", s.trace_id)
    assert re.fullmatch(r"[0-9a-f]{16}", s.span_id)
    assert s.parent_span_id is None


def test_nesting_shares_trace_and_links_parent():
    t, ex = make()
    with t.start_span("parent") as p:
        with t.start_span("child") as c:
            pass
    assert c.trace_id == p.trace_id
    assert c.parent_span_id == p.span_id
    assert [s.name for s in ex.spans] == ["child", "parent"]  # children finish first


def test_error_sets_status_and_error_type_then_reraises():
    t, ex = make()
    with pytest.raises(ValueError):
        with t.start_span("boom"):
            raise ValueError("x")
    assert ex.spans[0].status == "ERROR"
    assert ex.spans[0].attributes["error.type"] == "ValueError"


def test_rag_request_is_one_trace_with_genai_attrs():
    t, ex = make()
    RagApp(t).answer("refund please", tenant_id="acme", feature="support-bot")
    assert len({s.trace_id for s in ex.spans}) == 1
    names = {s.name for s in ex.spans}
    assert {"rag.request", "rag.retrieve", "rag.rerank", "chat fake-small"} <= names
    gen = next(s for s in ex.spans if s.name.startswith("chat"))
    for key in ("gen_ai.operation.name", "gen_ai.provider.name", "gen_ai.request.model",
                "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                "app.tenant_id", "app.prompt_version", "app.cost_usd"):
        assert key in gen.attributes


def test_cost_math():
    # 1M in + 1M out on fake-small = 0.15 + 0.60
    assert cost_usd("fake-small", 1_000_000, 1_000_000) == pytest.approx(0.75)


def test_metrics_hook_counts_tokens_and_errors():
    t, _ = make()
    t.on_end.append(metrics.metrics_hook)
    app = RagApp(t)
    before = metrics.COST.value(tenant="t1", feature="f1")
    app.answer("refund", tenant_id="t1", feature="f1")
    assert metrics.COST.value(tenant="t1", feature="f1") > before
    with pytest.raises(TimeoutError):
        app.answer("refund", tenant_id="t1", feature="f1", error_rate=1.0)
    assert metrics.ERRORS.value(tenant="t1", feature="f1") == 1


def test_prometheus_text_has_histogram_parts():
    text = metrics.registry.render()
    assert "# TYPE llm_request_duration_seconds histogram" in text
    assert 'le="+Inf"' in text
