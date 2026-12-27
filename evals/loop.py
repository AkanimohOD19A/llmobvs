"""Nightly eval loop for the compose `eval-nightly` service.

Runs one eval per interval. If the last run (from anyone: this loop, the CLI, the break-it
script) is younger than the interval, it waits out the remainder instead of running, so
waking a stopped stack never adds a surprise run that could resolve a live alert.

PROMPT_VERSION in the environment picks the prompt, so "ship a worse prompt" is:
    PROMPT_VERSION=v2_bad docker compose up -d eval-nightly
"""
import argparse
import os
import time

from evals import runner
from evals.sinks import ClickHouseSink


def wait_before_run(age_seconds: int | None, interval: int) -> int:
    """Seconds to wait before the next run, given the age of the latest run (None = unknown)."""
    if age_seconds is None or age_seconds >= interval:
        return 0
    return interval - age_seconds


def seconds_since_last_run() -> int | None:
    try:
        # An empty table gives max(ts) = 1970, i.e. a huge age, so it runs immediately.
        return int(ClickHouseSink().query(
            "SELECT dateDiff('second', max(ts), now()) FROM otel.eval_scores"))
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval-seconds", type=int,
                    default=int(os.getenv("EVAL_INTERVAL_SECONDS", "86400")))
    args = ap.parse_args()
    while True:
        age = seconds_since_last_run()
        wait = wait_before_run(age, args.interval_seconds)
        if wait:
            print(f"last eval run was {age}s ago; next run in {wait}s", flush=True)
            time.sleep(wait)
        try:
            runner.main(["--prompt-version", os.getenv("PROMPT_VERSION", "v1")])
        except Exception as exc:  # keep the loop alive if the stack is briefly down
            print(f"eval run failed: {exc}", flush=True)
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    main()
