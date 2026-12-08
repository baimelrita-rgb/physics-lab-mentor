"""QA for inquiry exercises (docs/23, stage 10, package E): acceptance and genericity, one run per exercise.

Every inquiry exercise in the library goes through the same checks, with no code per exercise:
  INQ-SOLVE   the simulated group (lab.flow.student_sim) reaches the end; a group that tests the wrong
              explanation does not verify it
  INQ-LEAK    no screen the group sees, from the first phase to the end, has a leak word of the answer
              (leak_terms of the key's cause) or the key's conclusion, outside the group's own writing
  INQ-TEACHER the teacher's card, log, abilities and the assessment assistant (draft, no key), with no name
  INQ-REPORT  the lesson in the class report (phases, abilities), the student report and the CSV
  INQ-PREP    the prep preview and the printable sheet
One JSON line per case and exercise, as tests/qa/api_qa.py writes:
    {"id": "INQ-LEAK:EXP-1", "title": ..., "status": "pass|fail", "detail": ...}

    python3 tests/qa/flow_qa.py out/qa-flow.jsonl
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))
os.environ.setdefault("STATE_DIR", tempfile.mkdtemp(prefix="flow-qa-"))
os.environ.setdefault("DEMO", "1")
os.environ.setdefault("AI_PROVIDER", "off")
os.environ.pop("ANTHROPIC_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402

from lab import app as appmod, brains, content  # noqa: E402
from lab.flow import exercises, student_sim  # noqa: E402
from lab.flow.session import FlowSession  # noqa: E402
from lab.ingest import load_all  # noqa: E402

RESULTS: list[dict] = []
RECS = load_all(content.DATA)
NAMES = ["אלה QA", "בן QA", "גל QA"]


def record(cid: str, title: str, ok: bool, detail: str = ""):
    RESULTS.append({"id": cid, "title": title, "status": "pass" if ok else "fail", "detail": detail})
    print(f"{'✓' if ok else '✗'} {cid}: {title}{(' · ' + detail) if detail else ''}")


def case(cid: str, title: str):
    def wrap(fn):
        try:
            ok, detail = fn()
        except Exception as e:                                   # a crash is a failure of the case, not of the run
            ok, detail = False, f"{type(e).__name__}: {e} @ {traceback.extract_tb(e.__traceback__)[-1].lineno}"
        record(cid, title, ok, detail)
        return fn
    return wrap


def forbidden(ex: dict) -> list[str]:
    key = ex.get("key") or {}
    words = list((brains.knowledge()["hypotheses"].get(key.get("cause", "")) or {}).get("leak_terms", []))
    if key.get("conclusion") and key["conclusion"] != "-":
        words.append(key["conclusion"])
    return [w for w in words if w]


class Watched(FlowSession):
    """The real flow, with every student screen kept (the screen the tablet would draw after each action)."""
    views: list[dict] = []

    def act(self, name, data):
        try:
            super().act(name, data)
        finally:
            Watched.views.append(self.student_view())


def screen_text(v: dict) -> str:
    """What the mentor and the system show; the group's own writing (records, summary) is theirs to keep."""
    return json.dumps({k: x for k, x in v.items() if k not in ("records", "summary")}, ensure_ascii=False)


def run_exercise(xid: str, ex: dict, t: TestClient):
    @case(f"INQ-SOLVE:{xid}", "הקבוצה המדומה מסיימת, וקבוצה שבודקת הסבר שגוי לא מאמתת אותו")
    def _():
        r = student_sim.solve(ex, recordings=RECS)
        w = student_sim.solve(ex, recordings=RECS, wrong=True)
        ok = r["ended"] == "done" and w["verdict"] != "matches"
        return ok, f"נכון: {r['ended']}/{r['verdict']} · שגוי: {w['ended']}/{w['verdict']}"

    @case(f"INQ-LEAK:{xid}", "אין מילת תשובה במסכי הקבוצה, מהשלב הראשון ועד הסוף")
    def _():
        Watched.views = []
        orig = student_sim.FlowSession
        student_sim.FlowSession = Watched
        try:
            student_sim.solve(ex, recordings=RECS)
        finally:
            student_sim.FlowSession = orig
        bad = sorted({w for v in Watched.views for w in forbidden(ex) if w in screen_text(v)})
        return not bad and bool(Watched.views), f"{len(Watched.views)} מסכים" + (f" · נמצא: {bad}" if bad else "")

    cls = f"QA {xid}"
    ids = [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": cls, "names": NAMES}).json()["students"]]
    live = t.post("/api/teacher/lessons", json={"exercise_id": xid, "setup_ack": True, "class_name": cls, "level": "G10"}).json()
    lid = live["lesson"]["id"]
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצת QA",
                                                         "members": ids}).json()["id"]
    f = appmod.FLOWS[fid]

    @case(f"INQ-TEACHER:{xid}", "כרטיס, יומן, יכולות ועוזר הערכה למורה, בלי שמות למודל")
    def _():
        lv = t.get(f"/api/teacher/lessons/{lid}").json()
        card = next(c for c in lv["cards"] if c["id"] == fid)
        f.act("end_open", {"missing": "חסרה לנו עוד מדידה כדי להכריע"})
        d = t.get(f"/api/teacher/flows/{fid}").json()
        a = t.get(f"/api/teacher/flows/{fid}/assist").json()
        ok = bool(card["phase"]) and len(d["abilities"]) == 4 and d["log"] and \
            a["report"]["question_to_ask"].endswith("?") and not any(n.split()[0] in json.dumps(a, ensure_ascii=False) for n in NAMES)
        return ok, f"שלב: {card['phase']} · יכולות: {len(d['abilities'])} · עוזר: {a['source']}"

    @case(f"INQ-REPORT:{xid}", "השיעור בדוח הכיתה, בדוח התלמיד וב־CSV")
    def _():
        t.post(f"/api/teacher/lessons/{lid}/close")
        rep = t.get("/api/teacher/class", params={"name": cls}).json()
        st = t.get(f"/api/teacher/students/{ids[0]}", params={"class_name": cls}).json()
        csv = t.get(f"/api/teacher/lessons/{lid}/export.csv")
        ok = any(s["state"].startswith("flow:") and s["sessions"] for s in rep["stages"]) and rep["abilities"]["items"] \
            and st["inquiry"] and csv.status_code == 200 and "קבוצת QA" in csv.text
        return ok, f"שלבים: {sum(1 for s in rep['stages'] if s['state'].startswith('flow:'))} · חקר בדוח התלמיד: {len(st['inquiry'])}"

    @case(f"INQ-PREP:{xid}", "תצוגה מקדימה בהכנה ודף הכנה להדפסה")
    def _():
        p = t.get(f"/api/teacher/prep/{xid}").json()
        sheet = t.get(f"/api/teacher/prep/{xid}/sheet", params={"level": "G10"})
        ok = p.get("kind") == "inquiry" and p["phases"] and sheet.status_code == 200 and "מה קורה בכל שלב" in sheet.text
        return ok, f"שלבים: {len(p['phases'])}"


def main(out: str):
    errs = __import__("lab.contracts", fromlist=["x"]).check_content()
    record("INQ-CONTENT", "בדיקות התוכן עוברות (חוזים, פתירות, מילים אסורות)", not errs and not brains.problems(),
           f"{len(errs)} שגיאות חוזה")
    t = TestClient(appmod.app)
    for xid, ex in sorted(exercises().items()):
        run_exercise(xid, ex, t)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        for r in RESULTS:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    bad = [r for r in RESULTS if r["status"] != "pass"]
    print(f"\nflow QA: {len(RESULTS)} · pass {len(RESULTS) - len(bad)} · fail {len(bad)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "tests" / "qa" / "out" / "qa-flow.jsonl")))
