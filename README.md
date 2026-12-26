# LLM Observability and Eval Dashboard

Lean, zero-cost build. Phase 1 is stdlib-only (pytest for tests).

## Run

    python3 -m pytest -q     # 7 tests
    python3 demo.py          # writes traces.jsonl, prints Prometheus text

## Layout

    telemetry/span_builder.py   hand-built OTel-shaped spans + GenAI attributes
    telemetry/metrics.py        Counter/Histogram + Prometheus text format
    app/rag.py                  fake RAG: retrieve -> rerank -> generate (no API keys)
    demo.py                     seeded traffic

## Things to poke at (this is how you learn it)

1. Open traces.jsonl. Find one trace_id; list its 4 spans and follow parent_span_id.
2. In app/rag.py, run with prompt_version="v2_bad" and compare answers.
3. In the metrics output, check that each `_bucket` count is cumulative.
4. Break something: raise inside rag.rerank and see which span gets ERROR.

## Roadmap

- [x] Phase 1: span builder + metrics from scratch
- [ ] Phase 2: swap in opentelemetry-sdk (keep span_builder as the "under the hood" module)
- [ ] Phase 3: Collector -> ClickHouse -> Grafana via docker compose
- [ ] Phase 4: fixture eval harness -> eval_scores table
- [ ] Phase 5: seeded generator + break-it demo + alerts
- [ ] Phase 6: Langfuse/Phoenix comparison write-up

GenAI semantic conventions are still "development" status; re-check attribute names upstream before Phase 2.
