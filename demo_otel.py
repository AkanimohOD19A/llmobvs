"""Phase 2 demo: same seeded traffic as demo.py, but through the real OTel SDK.

    python demo_otel.py                      -> prints a few spans to the console
    set OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318   (PowerShell: $env:OTEL_...)
    python demo_otel.py                      -> also sends to a Collector (Phase 3)
"""
import random

from opentelemetry.sdk.trace.export import ConsoleSpanExporter

from app.rag import RagApp
from telemetry.metrics import registry
from telemetry.otel_setup import OtelTracer, setup_tracing

# Console output is very verbose, so only print the first request's spans.
class FirstNConsole(ConsoleSpanExporter):
    def __init__(self, n):
        super().__init__()
        self.left = n

    def export(self, spans):
        if self.left <= 0:
            return None
        spans = spans[: self.left]
        self.left -= len(spans)
        return super().export(spans)


provider = setup_tracing(exporter=FirstNConsole(4), batch=False)
tracer = OtelTracer(provider)
app = RagApp(tracer, seed=7)

rng = random.Random(42)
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
        pass

tracer.flush()
print("\n--- metrics (first lines) ---")
print("\n".join(registry.render().splitlines()[:8]))
tracer.shutdown()
