import json
import urllib.request

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.rag import RagApp
from evals import runner, sinks
from evals.scorers import SCORERS
from telemetry.otel_setup import OtelTracer, setup_tracing
from telemetry.span_builder import ListExporter, Tracer


def make_otel():
    mem = InMemorySpanExporter()
    return OtelTracer(setup_tracing(exporter=mem, batch=False)), mem


def test_scorers():
    assert SCORERS["contains"]("Refunds take 5 Business Days", ["5 business days"]) == 1.0
    assert SCORERS["contains"]("only AES-256", ["AES-256", "TLS 1.3"]) == 0.0  # needs ALL
    assert SCORERS["contains_any"]("only AES-256", ["AES-256", "TLS 1.3"]) == 1.0
    assert SCORERS["regex"]("allows 100 requests per day", r"\d+ requests per day") == 1.0
    assert SCORERS["exact"](" Yes ", "yes") == 1.0


def test_fixture_tasks_load_and_are_valid():
    tasks = runner.load_tasks()
    assert len(tasks) >= 15
    assert all({"id", "input", "scorer", "expected"} <= set(t) for t in tasks)


def test_good_prompt_scores_well_bad_prompt_collapses():
    tasks = runner.load_tasks()
    good_sink, bad_sink = sinks.MemorySink(), sinks.MemorySink()
    t, _ = make_otel()
    app = RagApp(t)
    good = runner.run_eval(app, t, tasks, prompt_version="v1", sink=good_sink)
    bad = runner.run_eval(app, t, tasks, prompt_version="v2_bad", sink=bad_sink)
    assert 0.7 <= good["avg_score"] < 1.0   # hard tasks keep the baseline realistic
    assert bad["avg_score"] < 0.1
    assert bad["avg_score"] < good["avg_score"] - 0.5


def test_each_score_row_links_to_a_real_trace_with_the_app_spans():
    t, mem = make_otel()
    sink = sinks.MemorySink()
    runner.run_eval(RagApp(t), t, runner.load_tasks()[:3], prompt_version="v1", sink=sink)
    spans = mem.get_finished_spans()
    for row in sink.rows:
        same = [s for s in spans if format(s.context.trace_id, "032x") == row["trace_id"]]
        names = {s.name for s in same}
        assert {"eval.task", "rag.request", "rag.retrieve", "rag.rerank", "chat fake-small"} <= names


def test_hand_built_tracer_also_works_with_runner():
    ex = ListExporter()
    t = Tracer(exporters=[ex])
    sink = sinks.MemorySink()
    runner.run_eval(RagApp(t), t, runner.load_tasks()[:2], prompt_version="v1", sink=sink)
    assert {r["trace_id"] for r in sink.rows} <= {s.trace_id for s in ex.spans}


def test_row_shape_matches_clickhouse_table():
    t, _ = make_otel()
    sink = sinks.MemorySink()
    runner.run_eval(RagApp(t), t, runner.load_tasks()[:1], prompt_version="v1", sink=sink)
    assert set(sink.rows[0]) == {"run_id", "ts", "prompt_version", "task_id", "trace_id",
                                 "metric", "score", "passed"}
    assert len(sink.rows[0]["ts"]) == len("2026-12-27 05:00:00.123")


def test_sampling_is_reproducible_and_varies_by_seed():
    tasks = runner.load_tasks()
    a = [x["id"] for x in runner.sample_tasks(tasks, 0.8, seed=3)]
    b = [x["id"] for x in runner.sample_tasks(tasks, 0.8, seed=3)]
    c = [x["id"] for x in runner.sample_tasks(tasks, 0.8, seed=4)]
    assert a == b and a != c and len(a) == round(len(tasks) * 0.8)


def test_clickhouse_sink_posts_json_each_row(monkeypatch):
    seen = {}

    class FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b""

    def fake_urlopen(req, timeout=0):
        seen["url"], seen["body"] = req.full_url, req.data
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    sinks.ClickHouseSink(url="http://ch:8123").write([{"a": 1}, {"a": 2}])
    assert seen["url"].startswith("http://ch:8123/?")
    assert "INSERT+INTO+otel.eval_scores+FORMAT+JSONEachRow" in seen["url"]
    assert [json.loads(l) for l in seen["body"].decode().splitlines()] == [{"a": 1}, {"a": 2}]


def test_min_score_gate_returns_nonzero(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = runner.main(["--prompt-version", "v2_bad", "--sink", "none", "--no-export",
                        "--min-score", "0.5"])
    assert code == 1
    assert runner.main(["--sink", "none", "--no-export", "--min-score", "0.5"]) == 0


def test_duplicate_ids_rejected(tmp_path):
    (tmp_path / "a.yaml").write_text("- {id: x, input: q, scorer: exact, expected: a}\n"
                                      "- {id: x, input: q, scorer: exact, expected: a}\n")
    with pytest.raises(ValueError):
        runner.load_tasks(tmp_path)
