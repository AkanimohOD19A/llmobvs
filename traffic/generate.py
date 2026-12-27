"""Seeded live traffic through the OTel SDK.

    python -m traffic.generate --n 300 --sleep 0.05          # sends to http://localhost:4318
    python -m traffic.generate --n 20 --no-export             # dry run, no Collector needed

Phase 5 adds --backfill (historical timestamps) and bad-prompt runs.
"""
import argparse
import os
import random
import time

from app.rag import RagApp
from telemetry.otel_setup import OtelTracer, setup_tracing

TENANTS = {"acme": 0.5, "globex": 0.3, "initech": 0.2}
FEATURES = ["support-bot", "docs-search", "summarize"]
QUESTIONS = ["how do refund requests work?", "what are the limits?",
             "is my data security ok?", "how do I reach support?"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--sleep", type=float, default=0.05, help="seconds between requests")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--prompt-version", default="v1")
    ap.add_argument("--error-rate", type=float, default=0.05)
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()

    if not args.no_export:
        os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")

    tracer = OtelTracer(setup_tracing(service_name="rag-app"))
    app = RagApp(tracer, seed=args.seed)
    rng = random.Random(args.seed)

    errors = 0
    for _ in range(args.n):
        tenant = rng.choices(list(TENANTS), weights=TENANTS.values())[0]
        try:
            app.answer(rng.choice(QUESTIONS), tenant_id=tenant, feature=rng.choice(FEATURES),
                       prompt_version=args.prompt_version, error_rate=args.error_rate)
        except TimeoutError:
            errors += 1
        time.sleep(args.sleep)

    tracer.flush()
    tracer.shutdown()
    print(f"sent {args.n} requests ({errors} simulated errors)")


if __name__ == "__main__":
    main()
