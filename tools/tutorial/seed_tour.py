"""Groups for the tutorial's tour of experiment types: one group per archetype, stopped at the step that is
particular to it (a simulated group works it up to there), in closed lessons of the tutorial teacher.
The video shows each through the teacher's mirror. Writes {exercise id: {lesson, flow}} as JSON.
    STATE_DIR=... python3 tools/tutorial/seed_tour.py --owner rita --out tour.json
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from lab import content, demo  # noqa: E402
from lab.flow import loader, student_sim  # noqa: E402
from lab.ingest import load_all  # noqa: E402
from lab.lessons import Lesson  # noqa: E402
from lab.store import Store  # noqa: E402

# exercise -> where the simulated group stops: "test" (at its archetype's own test step), "start", or "wrong"
# (a group that tested the wrong explanation: the verification did not confirm it)
TOUR = {"EXP-3": "test", "EXP-4": "test", "EXP-1b": "test", "EXP-5": "test", "EXP-6": "test",
        "EXP-R02": "start", "EXP-1": "wrong"}


class _Stop(Exception):
    pass


def _drive(xid: str, stop: str, recs: dict):
    made = []
    real = student_sim.FlowSession

    def capture(*a, **k):
        f = real(*a, **k)
        made.append(f)
        return f
    saved = {n: getattr(student_sim, n) for n in ("_solve_series", "_solve_reference", "_solve_runs", "_solve_record", "_solve_reveal")}
    student_sim.FlowSession = capture
    start = time.time() - 900
    clock = student_sim.Clock
    student_sim.Clock = lambda t=start: clock(t)          # the run started a quarter of an hour ago
    if stop == "test":
        for n in saved:
            setattr(student_sim, n, lambda *a, **k: (_ for _ in ()).throw(_Stop()))
    try:
        if stop == "start":
            return real(xid, clock=time.time, recordings=recs)
        try:
            student_sim.solve(loader.exercise(xid), recordings=recs, wrong=(stop == "wrong"))
        except _Stop:
            pass
        return made[0]
    finally:
        student_sim.FlowSession, student_sim.Clock = real, clock
        for n, fn in saved.items():
            setattr(student_sim, n, fn)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    store = Store(Path(os.environ.get("STATE_DIR", ROOT / "var" / "state")))
    recs = load_all(content.DATA)
    out = {}
    for xid, stop in TOUR.items():
        lesson = Lesson(xid, clock=time.time, owner=a.owner, class_name=demo.CLASS, date=time.strftime("%Y-%m-%d"))
        f = _drive(xid, stop, recs)
        f.lesson_id, f.label = lesson.id, f"קבוצת {loader.exercise(xid)['title'].split('·')[0].strip()}"
        f.clock = time.time
        lesson.session_ids.append(f.id)
        lesson.closed, lesson.closed_at = True, time.time()
        store.save_session(f)
        store.save_lesson(lesson)
        out[xid] = {"lesson": lesson.id, "flow": f.id, "phase": f.phase}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
