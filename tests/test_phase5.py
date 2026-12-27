import pathlib

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.rag import RagApp
from telemetry.otel_setup import OtelTracer, setup_tracing
from telemetry.span_builder import ListExporter, Tracer
from traffic.generate import plan_offsets_ns

ROOT = pathlib.Path(__file__).resolve().parent.parent
yaml = pytest.importorskip("yaml")


def make_otel():
    mem = InMemorySpanExporter()
    return OtelTracer(setup_tracing(exporter=mem, batch=False)), mem


def test_offset_backdates_spans_but_keeps_durations():
    import time
    t, mem = make_otel()
    t.time_offset_ns = int(3600 * 1e9)  # one hour ago
    before = time.time_ns()
    RagApp(t).answer("refund", tenant_id="a", feature="f")
    for s in mem.get_finished_spans():
        assert s.start_time < before - int(3500 * 1e9)
        assert 0 <= s.end_time - s.start_time < int(2e9)  # still ms-scale, not an hour


def test_error_status_still_recorded_with_manual_span_lifecycle():
    t, mem = make_otel()
    with pytest.raises(TimeoutError):
        RagApp(t).answer("refund", tenant_id="a", feature="f", error_rate=1.0)
    errs = [s for s in mem.get_finished_spans() if s.status.status_code.name == "ERROR"]
    assert {s.name for s in errs} >= {"chat fake-small", "rag.request"}  # error bubbles up


def test_plan_offsets_in_window_sorted_oldest_first():
    offs = plan_offsets_ns(100, 24, seed=1)
    assert len(offs) == 100 and offs == sorted(offs, reverse=True)
    assert all(0 <= o < 24 * 3600 * 1e9 for o in offs)
    assert plan_offsets_ns(5, 0, seed=1) == [0] * 5
    assert plan_offsets_ns(100, 24, seed=1) == offs  # reproducible


def test_content_logged_only_when_flag_set(monkeypatch):
    monkeypatch.delenv("LLM_LOG_CONTENT", raising=False)
    ex = ListExporter()
    RagApp(Tracer(exporters=[ex])).answer("refund", tenant_id="a", feature="f")
    gen = next(s for s in ex.spans if s.name.startswith("chat"))
    assert "app.answer_preview" not in gen.attributes and gen.attributes["app.answer_chars"] > 0

    monkeypatch.setenv("LLM_LOG_CONTENT", "1")
    ex2 = ListExporter()
    RagApp(Tracer(exporters=[ex2])).answer("refund", tenant_id="a", feature="f",
                                           prompt_version="v2_bad")
    gen2 = next(s for s in ex2.spans if s.name.startswith("chat"))
    assert "depends" in gen2.attributes["app.answer_preview"]


def test_alert_rules_are_wired_consistently():
    cfg = yaml.safe_load((ROOT / "grafana/provisioning/alerting/alerts.yml").read_text())
    receivers = {c["name"] for c in cfg["contactPoints"]}
    assert cfg["policies"][0]["receiver"] in receivers
    url = cfg["contactPoints"][0]["receivers"][0]["settings"]["url"]
    assert url.startswith("http://alert-sink:8080")

    rules = cfg["groups"][0]["rules"]
    assert {r["uid"] for r in rules} == {"eval-score-drop", "cost-drift"}
    for r in rules:
        ids = {d["refId"] for d in r["data"]}
        assert r["condition"] in ids
        queries = [d for d in r["data"] if d["datasourceUid"] != "__expr__"]
        assert queries and all(q["datasourceUid"] == "clickhouse-otel" for q in queries)
        assert all(q["model"]["rawSql"].strip().upper().startswith("SELECT") for q in queries)
        exprs = {d["model"]["type"]: d["model"] for d in r["data"] if d["datasourceUid"] == "__expr__"}
        assert exprs["reduce"]["expression"] == "A" and exprs["threshold"]["expression"] == "B"


def test_compose_has_seed_nightly_and_sink_with_limits():
    c = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert {"clickhouse", "otel-collector", "grafana", "alert-sink", "seed", "eval-nightly"} <= set(c["services"])
    assert all("mem_limit" in s for s in c["services"].values())
    assert c["services"]["seed"]["restart"] == "no"
    env = c["services"]["eval-nightly"]["environment"]
    assert env["OTEL_EXPORTER_OTLP_ENDPOINT"].startswith("http://otel-collector")  # anchor merged
    assert "PROMPT_VERSION" in env


def test_dashboard_has_trace_evidence_panel():
    import json
    d = json.loads((ROOT / "grafana/dashboards/llm-observability.json").read_text(encoding="utf-8"))
    p = next(p for p in d["panels"] if "evidence" in p["title"].lower())
    assert "JOIN otel.otel_traces" in p["targets"][0]["rawSql"]
