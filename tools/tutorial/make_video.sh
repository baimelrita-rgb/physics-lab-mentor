#!/usr/bin/env bash
# Records the tutorial on the real system: the student tablet and the teacher's screen side by side,
# large Hebrew captions and a visible mouse with click marks. Silent by default (owner's choice);
# VOICE=1 adds a synthetic Hebrew voice (tts.py, espeak-ng from pip: espeakng-loader).
# Needs: Node with Playwright and Chromium, ffmpeg, Python with espeakng-loader, built web app (apps/web/dist).
# Uses its own temporary state folder: the system's real data is not touched.
# Output: tools/tutorial/out/chapters/NN-*.mp4 (one per chapter) and out/lab-mentor-tutorial.mp4 (all).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
STATE="$(mktemp -d)"
OUT="$HERE/out"
PORT="${PORT:-8003}"
python3 -c "import espeakng_loader" 2>/dev/null || python3 -m pip install -q espeakng-loader
rm -rf "$OUT" && mkdir -p "$OUT/chapters"
TOKEN=$(cd "$ROOT/apps/api" && python3 -c "
from lab.auth import Auth; from lab.security import StationTokens
Auth('$STATE').add_teacher('rita', 'ריטה', 'demo-password')
print(StationTokens('$STATE').issue('ST-1'))")
STATE_DIR="$STATE" python3 "$ROOT/tools/seed_demo_class.py" --owner rita >/dev/null
# exec: $! is the server itself, so the trap below really stops it.
(cd "$ROOT/apps/api" && STATE_DIR="$STATE" DEMO=0 COOKIE_SECURE=0 AI_PROVIDER=simulated REPLAY_SPEED=4 STUCK_SECONDS=45 \
   exec python3 -m uvicorn lab.app:app --port "$PORT" >"$OUT/server.log" 2>&1) &
SERVER=$!
python3 "$ROOT/tools/simulator/station_agent.py" --station ST-1 --token "$TOKEN" --url "http://127.0.0.1:$PORT" \
   --run N02_50HZ --speed 2 --loop >"$OUT/agent.log" 2>&1 &
AGENT=$!
trap 'kill $SERVER $AGENT 2>/dev/null; rm -rf "$STATE"' EXIT
for i in $(seq 40); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.5; done
grep -q "address already in use" "$OUT/server.log" && { echo "port $PORT is taken by another server"; exit 1; }

node "$HERE/studio.js" "http://127.0.0.1:$PORT" "$OUT"

# Voice: every narration clip at its moment in the chapter, mixed onto the chapter's video.
for webm in "$OUT"/*.webm; do
  id="$(basename "$webm" .webm)"
  python3 - "$OUT/$id.json" "$webm" "$OUT/chapters/$id.mp4" <<'PY'
import json, subprocess, sys
events, video, out = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3]
enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "25", "-movflags", "+faststart"]
if not events:   # captions only (the default): a silent video
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-an", *enc, out], check=True)
    sys.exit(0)
args = ["ffmpeg", "-v", "error", "-y", "-i", video]
for e in events:
    args += ["-i", e["wav"]]
parts = [f"[{i + 1}:a]adelay={max(0, int(e['t']))}|{max(0, int(e['t']))},aresample=44100[a{i}]" for i, e in enumerate(events)]
mix = "".join(f"[a{i}]" for i in range(len(events)))
graph = ";".join(parts) + f";{mix}amix=inputs={len(events)}:normalize=0:duration=longest,apad[aud]"
args += ["-filter_complex", graph, "-map", "0:v", "-map", "[aud]", "-shortest",
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "25",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out]
subprocess.run(args, check=True)
PY
done
ls "$OUT"/chapters/*.mp4 | sed "s/.*/file '&'/" > "$OUT/list.txt"
ffmpeg -v error -y -f concat -safe 0 -i "$OUT/list.txt" -c copy -movflags +faststart "$OUT/lab-mentor-tutorial.mp4"
rm -rf "$OUT"/*.webm "$OUT"/*.json "$OUT/list.txt" "$OUT/voice" "$OUT/raw"
echo "נוצר: $OUT/lab-mentor-tutorial.mp4 ופרקים ב־$OUT/chapters/"
