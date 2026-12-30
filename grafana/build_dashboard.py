"""Generates grafana/dashboards/llm-observability.json.  Run: python grafana/build_dashboard.py

Edit the SQL here, regenerate, and `docker compose restart grafana`.
ClickHouse stores span attributes as Map(String, String), so numbers need toXxxOrZero().
"""
import json
import pathlib

DS = {"type": "grafana-clickhouse-datasource", "uid": "clickhouse-otel"}
CHAT = "SpanName LIKE 'chat %'"
ERR = "StatusCode IN ('Error', 'STATUS_CODE_ERROR')"  # name differs across exporter versions


def target(sql: str, table: bool = False) -> dict:
    return {
        "datasource": DS, "refId": "A", "editorType": "sql",
        "queryType": "table" if table else "timeseries",
        "format": 1 if table else 0, "rawSql": sql.strip(),
    }


def panel(pid, title, x, y, w, h, sql, *, kind="timeseries", unit=None, table=False, desc="",
          time_from=None):
    defaults = {"unit": unit} if unit else {}
    p = {
        "id": pid, "type": kind, "title": title, "description": desc, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "targets": [target(sql, table)],
    }
    if time_from:  # per-panel relative time override, independent of the dashboard range
        p["timeFrom"] = time_from
    return p


panels = [
    panel(1, "Latency p50 / p95 (generation spans)", 0, 0, 12, 8, f"""
SELECT $__timeInterval(Timestamp) AS time,
       quantile(0.50)(Duration) / 1e9 AS p50_s,
       quantile(0.95)(Duration) / 1e9 AS p95_s
FROM otel.otel_traces
WHERE $__timeFilter(Timestamp) AND {CHAT}
GROUP BY time ORDER BY time""", unit="s", desc="Duration is stored in nanoseconds."),
    panel(2, "Error rate", 12, 0, 12, 8, f"""
SELECT $__timeInterval(Timestamp) AS time,
       countIf({ERR}) / count() * 100 AS error_pct
FROM otel.otel_traces
WHERE $__timeFilter(Timestamp) AND {CHAT}
GROUP BY time ORDER BY time""", unit="percent"),
    panel(3, "Tokens per interval", 0, 8, 12, 8, f"""
SELECT $__timeInterval(Timestamp) AS time,
       sum(toUInt64OrZero(SpanAttributes['gen_ai.usage.input_tokens']))  AS input_tokens,
       sum(toUInt64OrZero(SpanAttributes['gen_ai.usage.output_tokens'])) AS output_tokens
FROM otel.otel_traces
WHERE $__timeFilter(Timestamp) AND {CHAT}
GROUP BY time ORDER BY time"""),
    panel(4, "Cost per tenant and feature (selected range)", 12, 8, 12, 8, f"""
SELECT SpanAttributes['app.tenant_id'] AS tenant,
       SpanAttributes['app.feature']   AS feature,
       count()                         AS requests,
       sum(toFloat64OrZero(SpanAttributes['app.cost_usd'])) AS cost_usd
FROM otel.otel_traces
WHERE $__timeFilter(Timestamp) AND {CHAT}
GROUP BY tenant, feature ORDER BY cost_usd DESC""", kind="table", table=True),
    panel(5, "Nightly eval score, last 7 days (one point per run)", 0, 16, 24, 8, """
SELECT max(ts) AS time, avg(score) AS avg_score
FROM otel.eval_scores
WHERE $__timeFilter(ts)
GROUP BY run_id ORDER BY time""", desc="Always shows 7 days, whatever the dashboard range. Empty until the eval runner writes eval_scores.",
          time_from="7d"),
    panel(6, "Failing eval tasks: trace evidence (what broke)", 0, 24, 24, 9, """
SELECT e.ts AS ts, e.prompt_version AS eval_prompt, e.task_id AS task, e.score AS score,
       t.SpanAttributes['app.prompt_version']        AS span_prompt,
       t.SpanAttributes['gen_ai.usage.output_tokens'] AS output_tokens,
       t.SpanAttributes['app.answer_chars']          AS answer_chars,
       t.SpanAttributes['app.answer_preview']        AS answer_preview,
       e.trace_id AS trace_id
FROM otel.eval_scores AS e
LEFT JOIN otel.otel_traces AS t ON t.TraceId = e.trace_id AND t.SpanName LIKE 'chat %'
WHERE $__timeFilter(e.ts) AND e.passed = 0
ORDER BY e.ts DESC LIMIT 50""", kind="table", table=True,
          desc="Each failed eval task joined to its generation span. Compare the prompt version, "
               "output size and answer preview against a passing run. Needs LLM_LOG_CONTENT=1 for previews."),
]

dashboard = {
    "uid": "llm-observability", "title": "LLM Observability", "schemaVersion": 39,
    "version": 1, "editable": True, "refresh": "10s", "timezone": "browser",
    "time": {"from": "now-24h", "to": "now"}, "tags": ["llm", "otel"], "panels": panels,
}

out = pathlib.Path(__file__).parent / "dashboards" / "llm-observability.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(dashboard, indent=2), encoding="utf-8")
print("wrote", out)
