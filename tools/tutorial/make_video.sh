#!/usr/bin/env bash
# Records the tutorial on the real system, with no narration: large Hebrew captions and a visible mouse that
# points and clicks, the student tablet and the teacher's screen side by side, every flow of the system.
# Needs: Node with Playwright and Chromium, ffmpeg, built web app (apps/web/dist).
# Uses its own temporary state folder: the system's real data is not touched.
# Output: tools/tutorial/out/chapters/NN-*.mp4 (one per chapter) and out/lab-mentor-tutorial.mp4 (all).
# DRY=1 runs the script quickly (short pauses) to check that every step works.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
STATE="$(mktemp -d)"
OUT="$HERE/out"
PORT="${PORT:-8003}"
rm -rf "$OUT" && mkdir -p "$OUT/chapters"
(cd "$ROOT/apps/api" && python3 -c "
from lab.auth import Auth
Auth('$STATE').add_teacher('rita', 'ריטה', 'demo-password')")
STATE_DIR="$STATE" python3 "$ROOT/tools/seed_demo_class.py" --owner rita >/dev/null
# One group per type of experiment, stopped at its own step (chapter 7 shows them through the teacher's mirror).
STATE_DIR="$STATE" python3 "$HERE/seed_tour.py" --owner rita --out "$STATE/tour.json" >/dev/null
# exec: $! is the server itself, so the trap below really stops it.
(cd "$ROOT/apps/api" && STATE_DIR="$STATE" DEMO=0 COOKIE_SECURE=0 AI_PROVIDER=simulated FLOW_SPEED=3 STUCK_SECONDS=45 \
   exec python3 -m uvicorn lab.app:app --port "$PORT" >"$OUT/server.log" 2>&1) &
SERVER=$!
trap 'kill $SERVER 2>/dev/null; rm -rf "$STATE"' EXIT
for i in $(seq 40); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.5; done
grep -q "address already in use" "$OUT/server.log" && { echo "port $PORT is taken by another server"; exit 1; }

TOUR="$STATE/tour.json" node "$HERE/studio.js" "http://127.0.0.1:$PORT" "$OUT"

for webm in "$OUT"/*.webm; do
  id="$(basename "$webm" .webm)"
  ffmpeg -v error -y -i "$webm" -an -c:v libx264 -preset medium -crf 23 -pix_fmt yuv420p -r 25 -movflags +faststart "$OUT/chapters/$id.mp4"
done
ls "$OUT"/chapters/*.mp4 | sed "s/.*/file '&'/" > "$OUT/list.txt"
ffmpeg -v error -y -f concat -safe 0 -i "$OUT/list.txt" -c copy -movflags +faststart "$OUT/lab-mentor-tutorial.mp4"
rm -rf "$OUT"/*.webm "$OUT"/*.json "$OUT/list.txt" "$OUT/raw"
echo "נוצר: $OUT/lab-mentor-tutorial.mp4 ופרקים ב־$OUT/chapters/"
