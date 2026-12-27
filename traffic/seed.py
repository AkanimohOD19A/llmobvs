"""One-shot, idempotent seeder for the compose `seed` service.

Seeds 7 nights of eval history and 24h of backfilled traffic, but only if eval_scores is
empty, so waking a stopped stack (`docker compose up -d`) never duplicates the history.
    python -m traffic.seed            # seed if empty
    python -m traffic.seed --force    # seed again regardless
"""
import os
import subprocess
import sys
import time

from evals.sinks import ClickHouseSink


def already_seeded(sink: ClickHouseSink | None = None) -> bool:
    sink = sink or ClickHouseSink()
    try:
        return int(sink.query("SELECT count() FROM otel.eval_scores")) > 0
    except Exception:
        return False  # can't tell: let the seed run and surface any real error


STEPS = [
    ["-m", "evals.runner", "--history", "7"],
    ["-m", "traffic.generate", "--backfill-hours", "24", "--n", "600", "--sleep", "0"],
]


def main(argv: list[str] | None = None) -> int:
    force = "--force" in (sys.argv[1:] if argv is None else argv)
    if not force and already_seeded():
        print("already seeded (eval_scores has rows); skipping. Use --force to seed again.",
              flush=True)
        return 0
    time.sleep(float(os.getenv("SEED_WAIT_SECONDS", "10")))  # let the Collector start listening
    for step in STEPS:
        code = subprocess.call([sys.executable, *step])
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
