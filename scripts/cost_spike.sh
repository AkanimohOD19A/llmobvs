#!/usr/bin/env bash
# Cost-drift demo: same traffic on a model that costs 16x more per token.
#   bash scripts/cost_spike.sh
set -euo pipefail
python -m traffic.generate --n 200 --model fake-large --sleep 0.02
cat <<'EOF'

Look at: the "Cost per tenant and feature" panel, then Alerting > "Cost drifted above baseline"
and `docker compose logs alert-sink`. Needs the 24h backfill (docker compose up) as the baseline.
EOF
