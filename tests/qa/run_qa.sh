#!/usr/bin/env bash
# Runs the QA plan for the inquiry exercises (tests/qa/flow_qa.py): every exercise of the library through the same checks,
# with its own temporary data.   tests/qa/run_qa.sh [out dir]  -> <out>/qa-results.jsonl
# Browser checks of the tablet and the teacher screen: tests/e2e/smoke.cjs.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${1:-$ROOT/tests/qa/out}"
mkdir -p "$OUT"
python3 "$ROOT/tests/qa/flow_qa.py" "$OUT/qa-results.jsonl"

python3 - "$OUT/qa-results.jsonl" <<'PY'
import json, sys, collections
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
c = collections.Counter(r["status"] for r in rows)
print(f"\nQA: {len(rows)} results · pass {c['pass']} · partial {c['partial']} · fail {c['fail']} · not run {c['not_run']}")
PY
