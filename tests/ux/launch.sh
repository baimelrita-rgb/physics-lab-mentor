#!/usr/bin/env bash
# launch.sh PORT USER "DISPLAY NAME" -> a private lab server at http://127.0.0.1:PORT
# ROLE=content_admin for a coordinator account. Teacher login USER / demo-password, a seeded demo class, station ST-1 streaming from the simulator.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT=$1; U=${2:-teacher}; NAME=${3:-מורה}
STATE=${UX_STATE_ROOT:-/tmp/lab-ux}/state-$PORT
rm -rf "$STATE"; mkdir -p "$STATE"
TOKEN=$(cd $ROOT/apps/api && python3 -c "
from lab.auth import Auth; from lab.security import StationTokens
Auth('$STATE').add_teacher('$U', '$NAME', 'demo-password', role='${ROLE:-teacher}')
print(StationTokens('$STATE').issue('ST-1'))")
STATE_DIR="$STATE" python3 $ROOT/tools/seed_demo_class.py --owner "$U" >/dev/null
(cd $ROOT/apps/api && STATE_DIR="$STATE" DEMO=0 COOKIE_SECURE=0 REPLAY_SPEED=10 exec python3 -m uvicorn lab.app:app --port "$PORT" >"$STATE/server.log" 2>&1) &
echo $! > "$STATE/server.pid"
for i in $(seq 50); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.3; done
python3 $ROOT/tools/simulator/station_agent.py --station ST-1 --token "$TOKEN" --url "http://127.0.0.1:$PORT" --run N02_50HZ --speed 4 --loop >"$STATE/agent.log" 2>&1 &
echo $! > "$STATE/agent.pid"
echo "ready http://127.0.0.1:$PORT  login $U / demo-password"
