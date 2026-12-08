#!/usr/bin/env bash
# Runs the QA plan: API level (tests/qa/api_qa.py), inquiry exercises (tests/qa/flow_qa.py) and browser level on two emulated school
# tablets (tests/qa/browser_qa.cjs). Every run uses its own temporary data.
#   tests/qa/run_qa.sh [out dir]        -> <out>/qa-results.jsonl, <out>/shots/*.png
# Needs: Python deps of apps/api, Node with Playwright + Chromium, a built web app (apps/web/dist).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/tests/qa/out}"
mkdir -p "$OUT/shots"
: > "$OUT/qa-results.jsonl"

python3 "$ROOT/tests/qa/api_qa.py" "$OUT/qa-api.jsonl"
cat "$OUT/qa-api.jsonl" >> "$OUT/qa-results.jsonl"

# inquiry exercises (docs/23, stage 10): every exercise of the library through the same checks
python3 "$ROOT/tests/qa/flow_qa.py" "$OUT/qa-flow.jsonl"
cat "$OUT/qa-flow.jsonl" >> "$OUT/qa-results.jsonl"

for DEVICE in "iPad Pro 11 landscape" "Galaxy Tab S4 landscape"; do
  STATE="$(mktemp -d)"
  PORT=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1])")
  TOKEN=$(cd "$ROOT/apps/api" && python3 -c "
from lab.auth import Auth; from lab.security import StationTokens
Auth('$STATE').add_teacher('rita', 'ריטה', 'demo-password')
print(StationTokens('$STATE').issue('ST-1'))")
  STATE_DIR="$STATE" python3 "$ROOT/tools/seed_demo_class.py" --owner rita >/dev/null
  (cd "$ROOT/apps/api" && STATE_DIR="$STATE" DEMO=0 COOKIE_SECURE=0 REPLAY_SPEED=20 \
     exec python3 -m uvicorn lab.app:app --port "$PORT" >"$STATE/server.log" 2>&1) &
  SERVER=$!
  for i in $(seq 40); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.3; done
  python3 "$ROOT/tools/simulator/station_agent.py" --station ST-1 --token "$TOKEN" --url "http://127.0.0.1:$PORT" \
     --run N02_50HZ --speed 4 --loop >"$STATE/agent.log" 2>&1 &
  AGENT=$!
  node "$ROOT/tests/qa/browser_qa.cjs" "http://127.0.0.1:$PORT" "$DEVICE" "$OUT/qa-browser.jsonl" "$OUT/shots"
  cat "$OUT/qa-browser.jsonl" >> "$OUT/qa-results.jsonl"
  kill "$AGENT" "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null
  rm -rf "$STATE"
done

python3 - "$OUT/qa-results.jsonl" <<'EOF'
import json, sys, collections
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
c = collections.Counter(r["status"] for r in rows)
print(f"\nQA: {len(rows)} results · pass {c['pass']} · partial {c['partial']} · fail {c['fail']} · not run {c['not_run']}")
EOF
