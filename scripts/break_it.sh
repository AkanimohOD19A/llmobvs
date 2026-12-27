#!/usr/bin/env bash
# The break-it demo: ship a deliberately worse prompt and watch quality alerting catch it.
#   bash scripts/break_it.sh          (needs the stack up and seeded: docker compose up -d)
set -euo pipefail
export LLM_LOG_CONTENT=1   # store answer previews so the trace shows WHAT went wrong

echo "== 1/3  v2_bad prompt goes live: 150 requests =="
python -m traffic.generate --n 150 --prompt-version v2_bad --sleep 0.02

echo "== 2/3  tonight's eval runs against the new prompt =="
python -m evals.runner --prompt-version v2_bad

cat <<'EOF'

== 3/3  now look (give it 1-2 minutes) ==
  Grafana  http://localhost:3000   panel 5: eval line plunges; bottom table: failing tasks + trace evidence
  Alerting Grafana > Alerting > Alert rules > "Eval score dropped" goes Firing
  Webhook  docker compose logs alert-sink      (ALERT FIRING: Eval score dropped ...)

  Fix it:  python -m evals.runner     (good prompt again; the alert resolves on the next evaluation)
EOF
