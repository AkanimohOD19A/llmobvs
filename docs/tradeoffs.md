# One set of traces, three backends: Grafana + ClickHouse, Phoenix, Langfuse
 
The same OTel GenAI traces from this project can go to a general observability stack
(Grafana + ClickHouse) and to an LLM-specific tool (Phoenix, Langfuse). This note records
what each is good at, what I verified from documentation, and what I measured myself.
 
**Status:** the "documented", "gaps" and "measured" sections are filled in from a real run.
Two cells are still TODO (Phoenix disk size, grouping by tenant in Phoenix), and the Decision
paragraph is yours to write. Langfuse was read about, not run.
 
## Working hypothesis (to confirm or kill with the measurements below)
 
They are complements, not substitutes. Grafana + ClickHouse answers operational questions
across tenants and time: cost per tenant and feature, p95 latency, error rate, and alerts,
with eval scores one SQL join away. An LLM-specific tool answers "what happened inside this
one call": message-level views, prompt and trace inspection. The on-call story needs both:
the board tells you something broke, the trace tool tells you why.
 
## What the documentation says (read during the build)
 
| | Phoenix | Langfuse |
|---|---|---|
| OTLP ingest | HTTP on port 6006 at `/v1/traces`; gRPC on 4317 | HTTP only (JSON or protobuf) at `/api/public/otel`; gRPC not supported |
| GenAI semconv | Since 15.10.0, `gen_ai.*` is converted to OpenInference at ingest, automatically. OpenInference values win if both are present | Maps `gen_ai.*` for input, output, model, usage, and cost (`gen_ai.usage.cost`), plus other conventions; its own `langfuse.*` attributes win |
| Default storage | SQLite (`PHOENIX_SQL_DATABASE_URL`, working dir `PHOENIX_WORKING_DIR`), PostgreSQL supported | Not re-verified in this build. My understanding is a multi-service deployment (web, worker, Postgres, ClickHouse, Redis, object storage): check its self-hosting docs before quoting |
| Auth to send traces | The Docker image turns auth on by default (non-loopback bind), then trace ingestion needs an API key. Initial admin login `admin@localhost` / `admin`. The demo sets `PHOENIX_ENABLE_AUTH=false` | Secret key as a bearer token plus a project ID header, as documented when I read it. Re-check, since this has changed over versions |
 
## Gaps specific to THIS project's spans
 
These come from reading our own code against the docs above, and are worth testing:
 
1. **Provider name.** We emit `gen_ai.provider.name` (the current convention). The Phoenix
   mapping lists `gen_ai.system`. Expect the provider field to be missing in Phoenix unless
   it also maps the newer name. Check.
2. **No message content.** Our spans carry token counts and the model, but not
   `gen_ai.input.messages` or `gen_ai.output.message`. So Phoenix will show model and token
   counts but no conversation view. The answer preview lives in `app.answer_preview` (opt-in),
   which is just a custom attribute there. Fixing this means emitting the GenAI message
   attributes, behind the same privacy flag.
3. **Cost.** Our cost is `app.cost_usd`. Langfuse maps `gen_ai.usage.cost`, so it would not
   pick our cost up. Emitting that attribute is a one-line change if Langfuse is ever added.
4. **Our `app.*` attributes** (tenant, feature, prompt version) are plain custom attributes.
   Whether each tool lets you filter or group by them is something to check, because
   that is exactly what the Grafana board does well.
 
## How to run the comparison
 
```bash
docker compose -f docker-compose.yml -f docker-compose.phoenix.yml up -d
python -m traffic.generate --n 100
bash scripts/break_it.sh
bash scripts/footprint.sh
```
 
Open Phoenix (port 6006; forward it like Grafana) and try to answer the on-call question in
both tools: "the eval score dropped; which step broke?"
 
## Measured in this project
 
Measured on a free-tier GitHub Codespace with the fake model and synthetic traffic, so treat
the figures as a rough guide. Rows marked TODO were not measured yet.
 
| Question | Grafana + ClickHouse | Phoenix |
|---|---|---|
| Extra setup effort (steps, surprises) | Provisioned from files. Two surprises: Grafana reads provisioning only at startup, so the container had to be recreated, and an alert folder cannot share a name with a dashboard | One compose override and a second Collector config. Surprise: the Docker image turns auth on by default, so the Collector got HTTP 401 until `PHOENIX_ENABLE_AUTH=false` |
| Idle memory (`docker stats`) | Grafana about 222 MiB, ClickHouse about 230 MiB, Collector about 27 MiB: about 479 MiB together | About 580 MiB in one reading and about 684 MiB in another (limit 768 MiB) |
| Disk for the same N spans | 7,002 spans: 211 KiB compressed | TODO: re-run the updated `scripts/footprint.sh`, which now reads the Phoenix volume |
| Do LLM spans render as LLM spans (model, tokens)? | n/a | Yes for `chat`: LLM kind, model and token counts. The `rag.*` spans show as "unknown" kind, because the app sets no OpenInference span kind |
| Is the provider field populated? (gap 1) | n/a | Yes. `gen_ai.provider.name` is kept as sent, and Phoenix also sets `llm.system` to `fake` |
| Can you see the answer text? (gap 2) | via custom `app.answer_preview` (opt-in) | No. Output holds only the model name, and there is no input, because no message content is logged |
| Cost per tenant and feature across 24h | one SQL query, already a panel | Phoenix shows total cost as $0, because it has no price for the fake model. Our `app.cost_usd` is visible as a plain attribute |
| Alert when eval score or cost drifts | works: both rules fired and resolved | not tested |
| Time to find "why did the eval drop?" | The evidence table lists the failing tasks with their trace IDs. Not timed | Filtering on one `trace_id` returned the five spans of that request. Not timed |
| Filter or group by `app.tenant_id` / `app.prompt_version` | SQL, trivial | TODO: attributes are visible on the span; grouping not tried |
 
## Decision (write after the table is filled)
 
TODO: one paragraph. What you would run on day one of an LLM on-call rotation, what you would
add on day thirty, and what would change that answer (team size, volume, privacy constraints).
 
## Sources
 
- Phoenix, GenAI to OpenInference conversion: https://arize.com/docs/phoenix/release-notes/05-2026/05-15-2026-otel-semconv-conversion
- Phoenix, self-hosting configuration: https://www.arize.com/docs/phoenix/self-hosting/configuration
- Langfuse, OpenTelemetry integration: https://langfuse.com/docs/opentelemetry/introduction
 