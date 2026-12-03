"""The rubric of an inquiry exercise: the four abilities of its archetype (docs/21, section 11).

Each ability is a registered rule computed from the flow's records (never from a channel name), 0–2,
with the reason taken from the records. The teacher confirms; the total (out of 8) feeds the gradebook.
Words (titles, what each score means) are content: content/brains/abilities.yaml.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from . import registry

FILE = Path(__file__).resolve().parents[3] / "content" / "brains" / "abilities.yaml"


@lru_cache
def texts() -> dict:
    return yaml.safe_load(FILE.read_text(encoding="utf-8"))["abilities"]


def _valid_measurements(f) -> tuple[int, str]:
    saved = f.rec["windows"] + f.rec["snapshots"]
    if not saved:
        return 0, "לא נשמרה מדידה"
    refused = len(f.rec["refused"])
    return (2, f"{len(saved)} מדידות תקפות, בלי ניסיון שנדחה") if not refused else \
           (1, f"{len(saved)} מדידות תקפות, אחרי {refused} ניסיונות שנדחו")


def _one_variable(f) -> tuple[int, str]:
    if not f.rec["plans"]:
        return 0, "לא הוצעה בדיקה"
    rejected = sum(1 for e in f.rec["log"] if e["type"] == "plan.refused" and e.get("trigger") == "two_variables")
    return (2, "שינוי אחד מההצעה הראשונה") if not rejected else (1, f"שינוי אחד אחרי {rejected} הצעות שנדחו")


def _prediction_first(f) -> tuple[int, str]:
    if not f.rec["plans"]:
        return 0, "אין תחזית לפני בדיקה"
    early = bool(f.rec["predictions"])
    return (2, "תחזית אחרי הבסיס וגם לפני הבדיקה") if early else (1, "תחזית לפני הבדיקה")


def _conclusion_with_units(f) -> tuple[int, str]:
    c = f.rec.get("conclusion")
    if not c:
        return 0, "אין מסקנה"
    n, rows = c.get("numbers_with_units", 0), len(c.get("rows", []))
    if n >= 2 and rows >= 2:
        return 2, f"{n} מספרים עם יחידות, {rows} שורות"
    return 1, f"{n} מספרים עם יחידות, {rows} שורות"


def _event_order(f) -> tuple[int, str]:
    """The row of the change was taken while the station still ran (before a protection acted)."""
    tripped = sum(1 for r in f.rec["refused"] if r.get("trigger") == "after_trip_only")
    if not any((s.get("role") or s.get("label")) == "change" for s in f.rec["snapshots"]):
        return 0, "לא נשמר רגע השינוי"
    return (2, "רגע השינוי נשמר לפני מעבר המצב, מהניסיון הראשון") if not tripped else \
           (1, f"רגע השינוי נשמר אחרי {tripped} ניסיונות אחרי מעבר המצב")


def _mismatches(f) -> int:
    return sum(1 for e in f.rec["log"] if e["type"] in ("plan.refused", "recheck.refused") and e.get("trigger") == "mismatch_pair")


def _matched_comparison(f) -> tuple[int, str]:
    if not f.rec.get("reveals"):
        return 0, "לא הושוו שתי קריאות"
    n = _mismatches(f)
    return (2, "אותו ערוץ ואותו רגע בשני המקורות, מהבחירה הראשונה") if not n else \
           (1, f"אותו ערוץ ואותו רגע אחרי {n} בחירות שתוקנו")


def _independent_check(f) -> tuple[int, str]:
    rv = f.rec.get("reveals") or []
    if not rv:
        return 0, "לא נבדק מקור עצמאי"
    matched = any(v.get("reveal") is not None and v["verdict"] == "matches" for v in f.rec["verdicts"])
    return (2, "תחזית לפני החשיפה, והקריאה העצמאית תאמה אותה") if matched else \
           (1, "נבדק מקור עצמאי, והתחזית עוד לא אומתה")


def _recheck_other_time(f) -> tuple[int, str]:
    n = f.reveal_times()
    return (min(n, 2), {0: "לא נבדק מקור עצמאי", 1: "קריאה עצמאית ברגע אחד בלבד"}.get(n, f"קריאות עצמאיות ב־{n} רגעים שונים"))


def _scope_of_conclusion(f) -> tuple[int, str]:
    c = f.rec.get("conclusion")
    if not c or not c.get("text"):
        return 0, "אין מסקנה"
    n, over, rv = c.get("numbers_with_units", 0), c.get("overclaim"), "reveal" in (c.get("rows") or [])
    if c.get("ok") and n >= 2 and rv and not over:
        return 2, f"{n} מספרים עם יחידות, נשענת על המקור העצמאי, בגבולות הנתונים"
    why = [] + (["רחבה ממה שנמדד"] if over else []) + ([] if rv else ["בלי המקור העצמאי"]) + ([] if n >= 2 else [f"{n} מספרים עם יחידות"])
    return 1, "מסקנה: " + ", ".join(why or ["חלקית"])


RULES = {"valid_measurements": _valid_measurements, "one_variable": _one_variable,
         "prediction_first": _prediction_first, "conclusion_with_units": _conclusion_with_units,
         "event_order": _event_order, "matched_comparison": _matched_comparison, "independent_check": _independent_check,
         "recheck_other_time": _recheck_other_time, "scope_of_conclusion": _scope_of_conclusion}
for _name, _fn in RULES.items():
    registry.implement("ability_rule", _name, _fn)


def suggest(f) -> list[dict]:
    out = []
    for aid in f.archetype["abilities"]:
        rule = RULES.get(aid)
        score, why = rule(f) if rule else (None, "יחושב בשלב מאוחר יותר")
        t = texts().get(aid, {"title": aid, "levels": ["", "", ""]})
        out.append({"id": aid, "title": t["title"], "score": score, "why": why,
                    "meaning": t["levels"][score] if score is not None else ""})
    return out
