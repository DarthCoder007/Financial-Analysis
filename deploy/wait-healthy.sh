#!/usr/bin/env bash
# Waits until the local API answers (migrations run at startup).
set -euo pipefail
URL="${1:-http://127.0.0.1:8000/api/v1/health}"
for _ in $(seq 1 45); do
  if curl -fsS -m 5 -o /dev/null "$URL" 2>/dev/null; then
    echo "API is up"
    exit 0
  fi
  sleep 2
done
echo "API did not start; see: journalctl -u esvex -n 100" >&2
exit 1
