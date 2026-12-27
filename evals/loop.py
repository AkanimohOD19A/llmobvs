"""Nightly eval loop for the compose `eval-nightly` service.

Runs one eval, sleeps, repeats. PROMPT_VERSION in the environment picks the prompt, so
"ship a worse prompt" is:  PROMPT_VERSION=v2_bad docker compose up -d eval-nightly
"""
import argparse
import os
import time

from evals import runner


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval-seconds", type=int,
                    default=int(os.getenv("EVAL_INTERVAL_SECONDS", "86400")))
    args = ap.parse_args()
    while True:
        try:
            runner.main(["--prompt-version", os.getenv("PROMPT_VERSION", "v1")])
        except Exception as exc:  # keep the loop alive if the stack is briefly down
            print(f"eval run failed: {exc}", flush=True)
        time.sleep(args.interval_seconds)


if __name__ == "__main__":
    main()
