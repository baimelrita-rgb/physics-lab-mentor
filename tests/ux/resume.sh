#!/usr/bin/env bash
# resume.sh PORT -> restarts a teacher's server and station simulator, keeping all their data.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"; PORT=$1
STATE=${UX_STATE_ROOT:-/tmp/lab-ux}/state-$PORT
TOKEN=$(cd $ROOT/apps/api && python3 -c "from lab.security import StationTokens; print(StationTokens('$STATE').issue('ST-1'))")
(cd $ROOT/apps/api && STATE_DIR="$STATE" DEMO=0 COOKIE_SECURE=0 REPLAY_SPEED=10 exec python3 -m uvicorn lab.app:app --port "$PORT" >>"$STATE/server.log" 2>&1) &
echo $! > "$STATE/server.pid"
for i in $(seq 50); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.3; done
python3 $ROOT/tools/simulator/station_agent.py --station ST-1 --token "$TOKEN" --url "http://127.0.0.1:$PORT" --run N02_50HZ --speed 4 --loop >>"$STATE/agent.log" 2>&1 &
echo $! > "$STATE/agent.pid"
echo "resumed http://127.0.0.1:$PORT"
