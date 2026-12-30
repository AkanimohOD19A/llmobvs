# LLM Observability and Eval Dashboard

**The dashboard I'd want on day one of LLM on-call.** Instrument an LLM app end to end, store traces and eval scores in the same database, and get alerted when quality or cost drifts, with a trace that shows which step broke.

![The Grafana board, healthy](docs/img/board-healthy.png)

Everything here runs on a **fake LLM** with **synthetic traffic**, so it costs nothing and needs no API keys. The observability pipeline is real: OpenTelemetry → Collector → ClickHouse → Grafana, with the same traces also sent to Arize Phoenix.

---

## What this is, in plain English

An LLM app can get worse without ever crashing. A prompt change makes answers vaguer, a model swap triples the bill, and every request still returns HTTP 200. This project answers three on-call questions:

1. **Is something wrong?** Latency, error rate, tokens and cost per tenant and feature are on one board.
2. **Is it getting worse in quality?** A nightly eval runs 19 fixture questions and writes a score.
3. **Which step broke?** Every eval score is stored next to the `trace_id` of the call that produced it, so a bad score links to the exact trace.

### The break-it demo (the whole point)

Ship a deliberately worse prompt and watch the system catch it:

```mermaid
sequenceDiagram
    participant You
    participant App as RAG app
    participant CH as ClickHouse
    participant G as Grafana
    participant W as alert-sink
    You->>App: ship the v2_bad prompt and send traffic
    You->>App: run the nightly eval, 19 tasks
    App-->>CH: traces, tagged with the prompt version
    App-->>CH: eval scores, each with its trace id
    G->>CH: every minute, what was the latest eval score?
    CH-->>G: 0.00, below the 0.6 threshold
    G->>W: ALERT FIRING, Eval score dropped
    You->>G: open the failing-task table
    G->>CH: join each failed task to its trace
    Note over You,G: the trace shows prompt_version v2_bad and a short, vague answer
    You->>App: run the eval with the good prompt again
    G->>W: ALERT RESOLVED
```

![The eval score collapsing, with the alert firing](docs/img/board-broken.png)

---

## Architecture

```mermaid
flowchart LR
    TG["Traffic generator<br/>seeded, can backfill 24h"] --> APP
    EV["Eval runner<br/>19 fixture tasks"] --> APP

    subgraph APP["Instrumented app: fake RAG"]
        direction LR
        R["rag.request"] --> RT["rag.retrieve"] --> RR["rag.rerank"] --> LLM["chat model<br/>gen_ai.* attributes"]
    end

    APP -- "OTLP over HTTP, port 4318" --> COL["OpenTelemetry Collector"]
    COL --> CH[("ClickHouse<br/>otel_traces")]
    COL -. "optional override" .-> PX["Arize Phoenix"]
    EV -- "scores plus trace_id" --> ES[("ClickHouse<br/>eval_scores")]
    CH --> GF["Grafana board"]
    ES --> GF
    GF -- "alert rules" --> WH["alert-sink<br/>webhook receiver"]
```

### One request becomes one trace

A **span** is one timed step. A **trace** is all the spans that share a `trace_id`, linked by parent and child. One request here produces four spans:

```mermaid
flowchart TD
    T["one trace_id"] --> R["rag.request, the root"]
    R --> A["rag.retrieve"]
    R --> B["rag.rerank"]
    R --> C["chat fake-small<br/>model, tokens, cost, prompt_version"]
```

![One trace in Phoenix](docs/img/phoenix-trace.png)

The `chat` span follows the **OpenTelemetry GenAI semantic conventions** (`gen_ai.request.model`, `gen_ai.usage.input_tokens`, and so on). Those conventions are still marked *development* status upstream, so attribute names can change. This project pins what it used and flags it.

---

## How to read the board

| Panel | Question it answers | Healthy looks like | What the demo changes |
|---|---|---|---|
| Latency p50 / p95 | Are calls slow? | A few tens of ms (the fake LLM sleeps 5 to 30 ms) | Nothing; it shows latency does not catch a quality bug |
| Error rate | Are calls failing? | Near zero, with small blips from the 5% injected errors | Nothing; again, quality bugs do not raise errors |
| Tokens per interval | How much text is moving? | Input and output tokens rise and fall with traffic | The `v2_bad` prompt writes much shorter answers, so output tokens fall |
| Cost per tenant and feature | Who is spending what? | A table sorted by spend; the `eval` tenant is the eval harness itself | `scripts/cost_spike.sh` swaps in a 16x pricier model |
| Nightly eval score | Is quality drifting? | A line around 0.8 to 0.9, one point per run | Drops to 0 with the bad prompt |
| Failing tasks: trace evidence | Which step broke? | Only the 3 "hard" tasks the corpus can't answer | Fills with every task; the span shows `v2_bad` and a vague answer preview |

![The failing-task evidence table](docs/img/evidence-table.png)

**The lesson in the first two rows:** latency and error rate stayed green while quality collapsed. Only the eval score and the alert caught it.

---

## Run it

You need Docker. If you don't have it locally, use a **GitHub Codespace**: its default image already includes Docker and Python.

```bash
pip install -r requirements.txt
docker compose up -d --build      # stack + one-shot seeder (24h of traffic, 7 nights of evals)
docker compose logs -f seed       # Ctrl+C when it says it is done
```

Open Grafana on port 3000 (in a Codespace: Ports tab, or `echo http://localhost:3000` and Ctrl+click).
First run takes a few minutes to pull images.

```bash
bash scripts/break_it.sh          # ship the bad prompt, run the eval
docker compose logs alert-sink    # ALERT FIRING: Eval score dropped
python -m evals.runner            # good prompt again; the alert resolves
bash scripts/cost_spike.sh        # 16x pricier model; the cost alert fires
```

| Service | Port | What it is | Memory cap |
|---|---|---|---|
| Grafana | 3000 | The board and alert rules | 512 MB |
| OTel Collector | 4317, 4318 | Receives traces, writes to ClickHouse | 256 MB |
| ClickHouse | 8123 | Traces and eval scores | 1.5 GB |
| alert-sink | internal | Prints alert webhooks | 64 MB |
| seed, eval-nightly | none | Seeder (one-shot) and nightly eval loop | 256 MB, 128 MB |
| Phoenix (optional) | 6006 | Trace UI | 768 MB |

Optional Phoenix, as a second destination for the same traces:

```bash
docker compose -f docker-compose.yml -f docker-compose.phoenix.yml up -d
python -m traffic.generate --n 100
```

Everything binds to `127.0.0.1` and uses throwaway credentials. **It is a local demo, not a deployment.** Grafana runs with anonymous admin; keep forwarded ports Private.

Stop with `docker compose down` (add `-v` to wipe stored data).

### Without Docker: the first two phases

```bash
python -m pytest -q          # 43 tests
python demo.py               # hand-built spans -> traces.jsonl, plus Prometheus-format text
python demo_otel.py          # the same traffic through the real OTel SDK
```

---

## How it was built: six phases

Each phase leaves something that runs, so you never debug five unfamiliar systems at once.

| Phase | What it adds | What it teaches |
|---|---|---|
| 1 | Hand-built spans (`telemetry/span_builder.py`) and Prometheus-style metrics (`telemetry/metrics.py`), stdlib only | What a span *is*: ids, a parent link, timestamps, attributes |
| 2 | The real OpenTelemetry SDK behind the same interface; a test proves both describe a request identically | What the SDK does for you |
| 3 | Docker stack: Collector → ClickHouse → Grafana, board provisioned from code | The production path |
| 4 | Fixture eval harness; scores stored with `trace_id` | Evals as data you can join to traces |
| 5 | Backfilled seeder, two alert rules, evidence table, webhook sink | Closing the loop from signal to alert to cause |
| 6 | Phoenix as a second destination, and a trade-off write-up | When a general stack or an LLM-specific tool is the right one |

### Where things live

```
app/rag.py                    fake RAG app: retrieve, rerank, generate
telemetry/span_builder.py     Phase 1: spans from scratch
telemetry/otel_setup.py       Phase 2: the OTel SDK adapter
telemetry/metrics.py          Prometheus-format counters and histogram (teaching module, see limits)
evals/                        tasks/*.yaml, scorers, runner, nightly loop, ClickHouse sink
traffic/                      seeded generator (live and backfill) and the idempotent seeder
collector/                    Collector config (+ Phoenix override)
clickhouse/init.sql           eval_scores and model_prices tables
grafana/                      board generator, provisioning for datasource, dashboard, alerts
scripts/                      break_it.sh, cost_spike.sh, footprint.sh
docs/tradeoffs.md             Grafana + ClickHouse vs Phoenix vs Langfuse
```

---

## Things I got wrong or learned the hard way

- **An alert folder can't share a name with a dashboard.** Grafana silently skipped my alert rules until I renamed the folder (`failed to get or create folder ... same as one of its dashboards`). Provisioning is read at startup, so check the logs after changing it.
- **Phoenix's Docker image turns auth on by default** and then rejects traces without an API key. The Collector logged `HTTP Status Code 401` and the Phoenix project stayed empty. Fixed with `PHOENIX_ENABLE_AUTH=false` for local use.
- **Waking a stopped stack re-ran the seeder.** `docker compose up -d` restarts one-shot services too, so the seeder and the nightly loop now check whether data or a recent run already exists.
- **A fixture bug looked like a model bug.** One eval question said "secured" while the retrieval keyword was "security", so it failed on the *good* prompt. Eval sets need their own tests.
- **Content logging is opt-in** (`LLM_LOG_CONTENT=1`). Prompts and answers can hold user data and bloat storage.

## Limits, stated plainly

- The LLM, the corpus and the prices are **fake**. Scores and costs show the machinery working, not how a real model behaves.
- Traffic is **synthetic and seeded**, so it's repeatable but unrealistically tidy.
- `telemetry/metrics.py` is a from-scratch Prometheus-format module for learning. **No Prometheus server scrapes it**; the board reads ClickHouse.
- Single-node ClickHouse, short retention (3 days of raw spans), no TLS, throwaway passwords.
- The GenAI semantic conventions are in *development* status and may change.

## Grafana + ClickHouse vs Phoenix

See [`docs/tradeoffs.md`](docs/tradeoffs.md). The short version: they are complements. The board tells you *that* something broke, across tenants and over time, and can alert on it. An LLM-specific tool helps you inspect *why* one call went wrong.

---

## Glossary

| Term | Meaning |
|---|---|
| **Span** | One timed step with a name, start and end, status and attributes |
| **Trace** | All spans of one request, sharing a `trace_id` |
| **OTLP** | OpenTelemetry's wire protocol for sending telemetry |
| **Collector** | A relay that receives telemetry, batches it, and exports it to one or more backends |
| **Semantic conventions** | Agreed attribute names, like `gen_ai.usage.input_tokens`, so tools understand your data |
| **p95 latency** | The time 95% of requests beat; it exposes slow outliers that the average hides |
| **Eval** | A fixed set of questions with scoring rules, run repeatedly to measure answer quality |
| **Drift** | Quality, cost or latency moving away from its baseline without any code crash |
| **Backfill** | Writing historical data with past timestamps so a dashboard is not empty on day one |

## Sources

- OpenTelemetry GenAI semantic conventions and the capstone lessons this project follows: [AI Engineering from Scratch, observability and eval harness lessons](https://aiengineeringfromscratch.com/learn/capstone-projects/observability-otel-traces)
- [Phoenix: GenAI to OpenInference conversion](https://arize.com/docs/phoenix/release-notes/05-2026/05-15-2026-otel-semconv-conversion)
- [Phoenix: self-hosting configuration](https://www.arize.com/docs/phoenix/self-hosting/configuration)
- [Langfuse: OpenTelemetry integration](https://langfuse.com/docs/opentelemetry/introduction)
