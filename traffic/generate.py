"""Seeded traffic through the OTel SDK.

    python -m traffic.generate --n 300 --sleep 0.05                  # live, to localhost:4318
    python -m traffic.generate --backfill-hours 24 --n 600 --sleep 0 # fill the last 24h fast
    python -m traffic.generate --n 150 --prompt-version v2_bad       # ship a worse prompt
    python -m traffic.generate --n 200 --model fake-large            # cost spike (16x price)
    python -m traffic.generate --n 20 --no-export                    # dry run, no Collector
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


def plan_offsets_ns(n: int, hours: float, seed: int) -> list[int]:
    """How far in the past each request is stamped. Oldest first, so time moves forward."""
    if hours <= 0:
        return [0] * n
    rng = random.Random(seed)
    window = int(hours * 3600 * 1e9)
    return sorted((rng.randrange(window) for _ in range(n)), reverse=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--sleep", type=float, default=0.05, help="seconds between requests")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--prompt-version", default="v1")
    ap.add_argument("--model", default="fake-small", choices=["fake-small", "fake-large"])
    ap.add_argument("--error-rate", type=float, default=0.05)
    ap.add_argument("--backfill-hours", type=float, default=0.0,
                    help="spread requests across the past N hours instead of 'now'")
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()

    if not args.no_export:
        os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")

    tracer = OtelTracer(setup_tracing(service_name="rag-app"))
    app = RagApp(tracer, seed=args.seed)
    rng = random.Random(args.seed)
    offsets = plan_offsets_ns(args.n, args.backfill_hours, args.seed)

    errors = 0
    for offset in offsets:
        tracer.time_offset_ns = offset
        tenant = rng.choices(list(TENANTS), weights=TENANTS.values())[0]
        try:
            app.answer(rng.choice(QUESTIONS), tenant_id=tenant, feature=rng.choice(FEATURES),
                       prompt_version=args.prompt_version, model=args.model,
                       error_rate=args.error_rate)
        except TimeoutError:
            errors += 1
        time.sleep(args.sleep)

    tracer.time_offset_ns = 0
    tracer.flush()
    tracer.shutdown()
    where = f"over the past {args.backfill_hours:g}h" if args.backfill_hours else "now"
    print(f"sent {args.n} requests {where} [{args.prompt_version}, {args.model}] "
          f"({errors} simulated errors)")


if __name__ == "__main__":
    main()
