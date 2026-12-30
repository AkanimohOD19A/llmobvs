# Screenshot shot list

Save each image in `docs/img/` with exactly this filename. The README already points at them.
Crop out browser chrome and anything personal (Codespace URL, tabs, profile icons).

## Must have

| File | What to capture | How |
|---|---|---|
| `board-healthy.png` | The whole Grafana board in its healthy state, all six panels | The board now defaults to **Last 24 hours** (the eval panel shows 7 days). If it looks empty, re-seed first (see the README run steps). Capture before running `break_it.sh` |
| `board-broken.png` | The same board after the bad prompt, with the eval line dropped | Run `bash scripts/break_it.sh`, wait about a minute, refresh, and capture with the eval panel and the failing-task table visible |
| `evidence-table.png` | Close-up of the bottom "Failing eval tasks: trace evidence" table | Show the `v2_bad` prompt column, small answer sizes, and the answer preview |
| `phoenix-trace.png` | One trace in Phoenix showing the four-span tree | Click a trace; click the `chat fake-small` span so its attributes are visible. Already close to this in your last screenshot |

## Nice to have

| File | What to capture |
|---|---|
| `alert-firing.png` | Grafana > Alerting > Alert rules, with "Eval score dropped" in the Firing state |
| `alert-sink-log.png` | Terminal output of `docker compose logs alert-sink` showing FIRING, then RESOLVED |
| `board-recovered.png` | The board after `python -m evals.runner` (good prompt) brings the score back |
| `traces-jsonl.png` | Phase 1: `traces.jsonl` open in an editor, with one `trace_id` and `parent_span_id` visible. Shows what a span is, with no tools involved |

## More images that make the post richer

| File | What to capture |
|---|---|
| `cost-spike.png` | Cost panel after `bash scripts/cost_spike.sh`, plus the cost alert in Firing |
| `alert-rule-detail.png` | Open the `eval-score-drop` rule: query, threshold 0.6, state history |
| `panel-sql.png` | Edit view of one panel showing the ClickHouse SQL (shows traces and scores live in one store) |
| `clickhouse-rows.png` | `docker compose exec clickhouse clickhouse-client -q "SELECT SpanName, Duration, SpanAttributes FROM otel.otel_traces LIMIT 2 FORMAT Vertical"` |
| `phoenix-span-attrs.png` | Phoenix `chat fake-small` span, attributes tab (model, tokens) |
| `phoenix-trace-list.png` | Phoenix trace list with many rows |
| `eval-cli-good-vs-bad.png` | Terminal: `python -m evals.runner` (16/19) next to the `v2_bad` run (0/19) |
| `compose-ps-stats.png` | `docker compose ps` and `docker stats --no-stream` (the lean-footprint angle) |
| `codespace-running.png` | The Codespace with the stack up (the free-cloud angle) |
| `break-it.gif` | 20 to 30 second screen recording: run break_it, board drops, alert fires |

Ready-made, already in `docs/img/`: the three diagram PNGs (for platforms that do not render Mermaid) and `concept-green-board-red-quality.png`.

## Tips

- Dark theme is fine; keep it consistent across images.
- Capture at a wide window so panel titles are not truncated.
- If a panel looks empty, check the time range first.
