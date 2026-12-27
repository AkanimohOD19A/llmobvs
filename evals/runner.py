"""Fixture-task eval harness.

    python -m evals.runner                              # good prompt (v1) -> ClickHouse
    python -m evals.runner --prompt-version v2_bad      # the deliberately worse prompt
    python -m evals.runner --history 7                  # seed 7 nights of past runs (sampled)
    python -m evals.runner --sink jsonl --no-export     # no stack needed

Each task runs inside an `eval.task` span, so the app's whole trace (retrieve, rerank,
generate) hangs under it. The trace_id is stored next to the score: that join is what lets
you go from "the score dropped" to "this exact trace shows which step broke".
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pathlib
import random
import sys
import uuid

import yaml

from app.rag import RagApp
from evals.scorers import SCORERS
from evals.sinks import ClickHouseSink, JsonlSink, MemorySink

TASK_DIR = pathlib.Path(__file__).parent / "tasks"


def load_tasks(task_dir: pathlib.Path = TASK_DIR) -> list[dict]:
    tasks: list[dict] = []
    for path in sorted(task_dir.glob("*.yaml")):
        tasks += yaml.safe_load(path.read_text(encoding="utf-8")) or []
    ids = [t["id"] for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task ids")
    for t in tasks:
        if t["scorer"] not in SCORERS:
            raise ValueError(f"unknown scorer {t['scorer']!r} in task {t['id']}")
    return tasks


def _fmt_ts(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.") + f"{ts.microsecond // 1000:03d}"


def run_eval(app: RagApp, tracer, tasks: list[dict], *, prompt_version: str, sink,
             run_id: str | None = None, ts: dt.datetime | None = None,
             tenant: str = "eval", feature: str = "eval-harness") -> dict:
    run_id = run_id or uuid.uuid4().hex[:12]
    ts = ts or dt.datetime.now(dt.timezone.utc)
    rows: list[dict] = []

    for task in tasks:
        answer, trace_id = "", ""
        try:
            with tracer.start_span("eval.task", app__eval_run_id=run_id,
                                   app__eval_task_id=task["id"]) as span:
                trace_id = span.trace_id
                answer = app.answer(task["input"], tenant_id=tenant, feature=feature,
                                    prompt_version=prompt_version, error_rate=0.0)
        except Exception:  # a crashed task scores 0; the error span is already recorded
            answer = ""
        score = SCORERS[task["scorer"]](answer, task["expected"])
        rows.append({
            "run_id": run_id, "ts": _fmt_ts(ts), "prompt_version": prompt_version,
            "task_id": task["id"], "trace_id": trace_id, "metric": "correctness",
            "score": score, "passed": int(score >= 1.0),
        })

    sink.write(rows)
    avg = sum(r["score"] for r in rows) / len(rows) if rows else 0.0
    return {"run_id": run_id, "prompt_version": prompt_version, "tasks": len(rows),
            "avg_score": avg, "passed": sum(r["passed"] for r in rows),
            "failed_ids": [r["task_id"] for r in rows if not r["passed"]]}


def sample_tasks(tasks: list[dict], fraction: float, seed: int) -> list[dict]:
    if fraction >= 1.0:
        return tasks
    k = max(1, round(len(tasks) * fraction))
    return random.Random(seed).sample(tasks, k)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--prompt-version", default="v1")
    ap.add_argument("--sink", choices=["clickhouse", "jsonl", "none"], default="clickhouse")
    ap.add_argument("--clickhouse-url", default=None)
    ap.add_argument("--days-ago", type=int, default=0, help="stamp this run N days in the past")
    ap.add_argument("--history", type=int, default=0,
                    help="seed N past nightly runs (v1, 80%% sample each, different per night)")
    ap.add_argument("--sample", type=float, default=1.0, help="fraction of tasks to run")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--min-score", type=float, default=None,
                    help="exit 1 if avg score is below this (a CI-style gate)")
    ap.add_argument("--no-export", action="store_true", help="do not send traces over OTLP")
    args = ap.parse_args(argv)

    if not args.no_export:
        os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    from telemetry.otel_setup import OtelTracer, setup_tracing  # after env is set

    tracer = OtelTracer(setup_tracing(service_name="eval-runner"))
    app = RagApp(tracer, seed=7)
    tasks = load_tasks()
    sink = {"clickhouse": lambda: ClickHouseSink(args.clickhouse_url),
            "jsonl": JsonlSink, "none": MemorySink}[args.sink]()

    now = dt.datetime.now(dt.timezone.utc)
    plan: list[tuple[int, str, float, int]]  # (days_ago, prompt_version, sample, seed)
    if args.history:
        plan = [(d, "v1", 0.8, d) for d in range(args.history, 0, -1)]
    else:
        plan = [(args.days_ago, args.prompt_version, args.sample, args.seed)]

    last = None
    for days_ago, pv, frac, seed in plan:
        last = run_eval(app, tracer, sample_tasks(tasks, frac, seed), prompt_version=pv,
                        sink=sink, ts=now - dt.timedelta(days=days_ago))
        print(f"run {last['run_id']} [{pv}] {last['passed']}/{last['tasks']} passed, "
              f"avg {last['avg_score']:.3f}" + (f", days_ago={days_ago}" if days_ago else ""))
    if last and last["failed_ids"] and not args.history:
        print("failed:", ", ".join(last["failed_ids"]))

    tracer.flush()
    tracer.shutdown()
    if args.min_score is not None and last and last["avg_score"] < args.min_score:
        print(f"FAIL: avg {last['avg_score']:.3f} < min {args.min_score}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
