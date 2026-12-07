"""Create a demo class with past lessons (recording lessons, then inquiry lessons on the skeleton), so the "class" tab has something to show.

Teachers can also do this from the class screen ("כיתה לדוגמה"), with no restart. From a terminal
(the server must be restarted afterwards to load them):
    python3 tools/seed_demo_class.py                 # visible in demo mode / to every teacher
    python3 tools/seed_demo_class.py --owner rita    # only for this teacher
Remove it with --remove. The profiles live in apps/api/lab/demo.py.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from lab import content, demo  # noqa: E402
from lab.ingest import load_all, resolve  # noqa: E402
from lab.roster import Roster  # noqa: E402
from lab.store import Store  # noqa: E402

CLASS = demo.CLASS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", default="")
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    state = Path(os.environ.get("STATE_DIR", ROOT / "var" / "state"))
    store = Store(state)
    # Remove an earlier demo class first, so running twice does not duplicate it.
    for lid, data in store.db.execute("SELECT id, data FROM lessons").fetchall():
        d = json.loads(data)
        if d.get("class_name") == CLASS:
            store.delete_lesson(lid, d.get("session_ids", []))
    roster = Roster(state)
    roster.remove_class(a.owner, CLASS)
    if a.remove:
        print("הכיתה לדוגמה נמחקה. הפעילו מחדש את השרת.")
        return
    recs = load_all(content.DATA)
    rec = resolve(recs, content.exercises()["exercises"]["EX-01"]["recording"])
    built = demo.build(a.owner, rec, roster, recordings=recs)
    for lesson, sessions in built:
        for s in sessions:
            store.save_session(s)
        store.save_lesson(lesson)
    print(f"נוצרה כיתה לדוגמה: {CLASS}, {len(demo.NAMES)} תלמידים, {len(built)} שיעורים (מהם {len(demo.INQ_PLANS)} ניסויי חקר), {len(demo.GROUPS)} קבוצות. הפעילו מחדש את השרת.")


if __name__ == "__main__":
    main()
