#!/usr/bin/env bash
# Sample docker stats into CSV while the load runs.
# Usage: ./measure.sh results/a.csv 15 [duration_seconds]
set -euo pipefail

OUT="${1:-results/lab.csv}"
INTERVAL="${2:-15}"
DURATION="${3:-0}"

mkdir -p "$(dirname "$OUT")"
echo "timestamp,container,cpu_percent,mem_usage,mem_percent,net_io,block_io" > "$OUT"
echo "Sampling docker stats every ${INTERVAL}s into $OUT (Ctrl+C to stop)"

end=$(( $(date +%s) + DURATION ))
while :; do
  ts=$(date +%Y-%m-%dT%H:%M:%S)
  docker stats --no-stream --format '{{json .}}' | while IFS= read -r line; do
    printf '%s\n' "$line" | python3 -c '
import json,sys
s=json.load(sys.stdin)
print(",".join([
    sys.argv[1], s["Name"],
    s["CPUPerc"].rstrip("%"),
    s["MemUsage"].replace(" ",""),
    s["MemPerc"].rstrip("%"),
    s["NetIO"], s["BlockIO"],
]))
' "$ts" >> "$OUT"
  done
  if [ "$DURATION" -gt 0 ] && [ "$(date +%s)" -ge "$end" ]; then
    break
  fi
  sleep "$INTERVAL"
done

docker system df | tee -a "${OUT%.csv}-df.txt"
