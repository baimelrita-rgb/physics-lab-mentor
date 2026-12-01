"""Check the connection to Claude once the API key is in place (docs/15, "ברגע שיש מפתח").

Run from the repository root, with the key in the environment (never in a file in the repository):
    python3 tools/ai_check.py            # one short call per task, prints OK or what failed
    python3 tools/ai_check.py --dry      # no network: the same checks through the simulated provider

It sends only made-up data from the demo recording: no student, no name, no class.
Each task goes through the same gateway, validator and fallback the app uses, so OK here means
OK in the classroom. Exit code 0 when every task answered and passed its validator.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry", action="store_true", help="simulated provider, no network")
    a = ap.parse_args()
    os.environ["AI_PROVIDER"] = "simulated" if a.dry else "claude"

    from lab import assessor, content, llm
    from lab.ai_provider import ClaudeProvider
    from lab.ingest import load_all
    from lab.session import Session
    from lab.tutor import Tutor

    if not a.dry and not ClaudeProvider().ready:
        print("אין מפתח: ANTHROPIC_API_KEY לא מוגדר בסביבה שבה השרת רץ. ראו docs/15, חלק ״חיבור המפתח״.")
        return 2
    gw = llm.Gateway()
    print(f"ספק: {gw.provider_label} · מודל ניסוח: {llm.MODEL_PHRASE} · מודל סיווג: {llm.MODEL_CLASSIFY}")

    recs = load_all(ROOT / "data")
    ex = content.exercises()["exercises"]["EX-01"]
    s = Session("EX-01", recs[ex["recording"]] if ex["recording"] in recs else next(iter(recs.values())))
    s.tutor = Tutor(gw)
    s.advance()
    s.submit_prediction({"speed_rpm": "down", "f_drive_hz": "same"})

    results = []

    def check(name, fn):
        try:
            ok, info = fn()
        except Exception as e:  # report, never crash: this is a diagnostic
            ok, info = False, f"{type(e).__name__}: {str(e)[:160]}"
        results.append(ok)
        print(f"{'✓' if ok else '✗'} {name}: {info}")

    def classify():
        out = gw.classify("אולי המומנט עלה כי העומס גדל", state="HYPOTHESIZE", codes=s.ex["hypothesis_options"], channels=[])
        return out.get("intent") in llm.INTENTS + ["unclear"], f"intent={out.get('intent')}"

    def phrase():
        out, fails = gw.phrase(move="probe", state="EVIDENCE", approved="איזה ערוץ יעזור להכריע בין ההשערות?",
                               facts=[], student_text="מה לבדוק עכשיו?", forbidden=list(s.key.get("leak_terms", [])),
                               misconceptions=[])
        return out is not None, (out or {}).get("text") or f"נפל בבדיקה: {fails}"

    def report(kind):
        def run():
            res = {"assess": lambda: assessor.group_assessment(gw, s),
                   "reflection": lambda: assessor.reflection(gw, s)}[kind]()
            return res["source"] == "llm", res["source_label"] + (f" · {res['failures']}" if res["failures"] else "")
        return run

    check("סיווג שאלה (classify)", classify)
    check("ניסוח תשובת מנטור (phrase)", phrase)
    check("עוזר הערכה למורה (assess)", report("assess"))
    check("סיכום אישי לקבוצה (reflection)", report("reflection"))
    for e in gw.log:
        if not e.get("ok", True) or e.get("fails"):
            print("  יומן:", e)
    print("הכול תקין." if all(results) else "יש בעיה. המערכת ממשיכה לעבוד עם טקסטים מאושרים וטיוטות, עד שזה מתוקן.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
