"""Run: python3 demo.py   ->  writes traces.jsonl and prints /metrics text."""
import os
import random

from app.rag import RagApp
from telemetry.metrics import metrics_hook, registry
from telemetry.span_builder import JsonlExporter, Tracer

OUT = "traces.jsonl"
if os.path.exists(OUT):
    os.remove(OUT)

tracer = Tracer(exporters=[JsonlExporter(OUT)])
tracer.on_end.append(metrics_hook)
app = RagApp(tracer, seed=7)

rng = random.Random(42)  # seeded: same traffic every run
tenants = {"acme": 0.5, "globex": 0.3, "initech": 0.2}
features = ["support-bot", "docs-search", "summarize"]
questions = ["how do refund requests work?", "what are the limits?",
             "is my data security ok?", "how do I reach support?"]

for _ in range(60):
    tenant = rng.choices(list(tenants), weights=tenants.values())[0]
    try:
        app.answer(rng.choice(questions), tenant_id=tenant,
                   feature=rng.choice(features), error_rate=0.05)
    except TimeoutError:
        pass  # the span already recorded the error

print(f"wrote {OUT}")
print(registry.render())
