#!/usr/bin/env bash
# Numbers for the "Measured" table in docs/tradeoffs.md. Run after some traffic:
#   bash scripts/footprint.sh
CH="http://localhost:8123/?user=otel&password=otel"

echo "== memory (idle) =="
docker stats --no-stream --format "table {{.Name}}\t{{.MemUsage}}"

echo; echo "== ClickHouse: spans and on-disk size =="
curl -s "$CH" --data-binary "SELECT count() AS spans FROM otel.otel_traces"
curl -s "$CH" --data-binary "SELECT formatReadableSize(sum(bytes_on_disk)) AS compressed_size FROM system.parts WHERE active AND database = 'otel' AND table = 'otel_traces'"

echo; echo "== Phoenix: data directory size (only if the Phoenix override is running) =="
docker compose exec -T phoenix du -sh /mnt/data 2>/dev/null || echo "(phoenix not running, or du unavailable in its image)"
