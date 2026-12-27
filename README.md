# LLM Observability and Eval Dashboard

Lean, zero-cost build. Phase 1 is stdlib-only (pytest for tests).

## Run

    python -m pytest -q      # 43 tests (Windows: use python, not python3)
    python demo.py           # Phase 1: hand-built spans -> traces.jsonl + Prometheus text
    python demo_otel.py      # Phase 2: same traffic through the real OTel SDK

## Layout

    telemetry/span_builder.py   hand-built OTel-shaped spans + GenAI attributes
    telemetry/metrics.py        Counter/Histogram + Prometheus text format
    app/rag.py                  fake RAG: retrieve -> rerank -> generate (no API keys)
    telemetry/otel_setup.py     Phase 2: OTel SDK behind the same interface + metrics processor
    demo.py / demo_otel.py      seeded traffic (hand-built vs SDK)

## Phase 3: run the stack (Docker Desktop must be running)

    docker compose up -d
    docker compose ps                       # clickhouse should say healthy
    python -m traffic.generate --n 300      # sends OTLP to localhost:4318
    docker compose logs otel-collector --tail 20     # look for "spans" counts
    curl.exe "http://localhost:8123/?user=otel&password=otel" --data-binary "SELECT count() FROM otel.otel_traces"

Then open http://localhost:3000 (the LLM Observability board). The eval panel stays empty until Phase 4.
Edit panel SQL in grafana/build_dashboard.py, run it, then `docker compose restart grafana`.
Stop everything: `docker compose down` (add `-v` to also wipe stored data).

### No Docker on your PC? Use a GitHub Codespace

1. Push this folder to a private GitHub repo (.gitignore already excludes .venv).
2. Repo page > Code > Codespaces > Create codespace on main (the default image already has Docker + Python; then `pip install -r requirements.txt`).
3. In the codespace terminal run the Phase 3 commands above (use `curl`, not `curl.exe`, and `python`).
4. Open the forwarded port 3000 (Ports tab). Keep it Private: Grafana runs with anonymous admin.
5. Stop the codespace when you're done (it counts against your free monthly allowance).

## Phase 4: eval harness (stack from Phase 3 must be up)

    python -m evals.runner --history 7                 # seed a week of past nightly runs
    python -m evals.runner                             # tonight's run with the good prompt (v1)
    python -m evals.runner --prompt-version v2_bad     # the deliberately worse prompt
    curl "http://localhost:8123/?user=otel&password=otel" --data-binary "SELECT run_id, prompt_version, round(avg(score),3) FROM otel.eval_scores GROUP BY run_id, prompt_version ORDER BY max(ts)"

Fixtures live in evals/tasks/*.yaml. Three "hard" tasks fail even with the good prompt on purpose
(topics the corpus does not cover), so the baseline sits below 100%.
Each score row stores the trace_id of the run that produced it. Eval traffic is tagged tenant "eval".

## Phase 5: one command, then break it

    docker compose up -d --build     # stack + seeder: 24h of traffic and 7 nights of evals in ~2-5 min
    docker compose logs -f seed      # watch it finish ("sent 600 requests over the past 24h")

Fresh-clone test of the "five minutes" claim: `docker compose down -v` first (this wipes stored data).

The break-it demo (a deliberately worse prompt):

    bash scripts/break_it.sh
    docker compose logs alert-sink   # ALERT FIRING: Eval score dropped ...

1. Panel 5 (eval score) drops from ~0.8 to 0.0.
2. Alerting > Alert rules > "Eval score dropped" goes Firing; the webhook lands in alert-sink.
3. The bottom table joins each failed task to its trace: the generation span shows
   `app.prompt_version = v2_bad`, a much smaller answer, and the answer preview.

Troubleshooting:
- Grafana reads provisioning files only at startup. After pulling new files run
  `docker compose up -d --build` (or `docker compose restart grafana`) and check
  `docker compose logs grafana 2>&1 | grep -i "provisioning.alerting"`.
- A codespace stops when idle and its containers stop with it. Wake everything with `docker compose up -d`.
  The seeder and nightly loop are safe to re-run: they skip if data/recent runs already exist.
- Browser shows "HTTP ERROR 401" on the Grafana URL: that is Codespaces port auth, not Grafana.
  Open it from the VS Code Ports tab (globe icon) while signed in to GitHub.

Cost drift: `bash scripts/cost_spike.sh` (16x pricier model) fires "Cost drifted above baseline".
Fix it: `python -m evals.runner` (good prompt) and the alert resolves on the next evaluation.
Ship the bad prompt through the nightly service instead: `PROMPT_VERSION=v2_bad docker compose up -d eval-nightly`.
Answer previews are opt-in (`LLM_LOG_CONTENT=1`) because prompts and answers can hold user data.

## Phase 6: the same traces in Phoenix

    docker compose -f docker-compose.yml -f docker-compose.phoenix.yml up -d
    python -m traffic.generate --n 100
    bash scripts/footprint.sh                  # numbers for the write-up

Open Phoenix on port 6006 (same port-forward trick as Grafana: `echo http://localhost:6006`, then Ctrl+click).
Then fill in the measured table in docs/tradeoffs.md. Known gaps to test are listed there
(provider name, no message content, cost attribute).

## Things to poke at (this is how you learn it)

1. Open traces.jsonl. Find one trace_id; list its 4 spans and follow parent_span_id.
2. In app/rag.py, run with prompt_version="v2_bad" and compare answers.
3. In the metrics output, check that each `_bucket` count is cumulative.
4. Break something: raise inside rag.rerank and see which span gets ERROR.

## Roadmap

- [x] Phase 1: span builder + metrics from scratch
- [x] Phase 2: swap in opentelemetry-sdk (span_builder kept as the "under the hood" module)
- [x] Phase 3 (files written; first live run is yours): Collector -> ClickHouse -> Grafana via docker compose
- [x] Phase 4: fixture eval harness -> eval_scores table
- [x] Phase 5 (files written; first live run is yours): seeded generator + break-it demo + alerts
- [~] Phase 6: Phoenix wiring done (untested live); docs/tradeoffs.md needs your measurements

GenAI semantic conventions are still "development" status; re-check attribute names upstream before relying on them.
