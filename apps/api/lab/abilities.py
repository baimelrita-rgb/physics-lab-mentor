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


def _series_verdicts(f) -> list[dict]:
    return [v for v in f.rec["verdicts"] if v.get("shape")]


def _shape_prediction(f) -> tuple[int, str]:
    """The shape was predicted before the series; did the points take that shape?"""
    pred = next((p for p in f.rec["predictions"] if p.get("shape")), None)
    if pred is None:
        return 0, "לא נבחרה צורה לפני המדידה"
    vs = _series_verdicts(f)
    names = f.shape_names()
    if not vs:
        return 1, f"נחזתה צורה ({names.get(pred['shape'], pred['shape'])}), והסדרה עוד לא הושלמה"
    if vs[0]["shape"] == pred["shape"]:
        return 2, f"הצורה נחזתה לפני המדידה ({names.get(pred['shape'], pred['shape'])}), והנקודות תאמו אותה"
    return 1, f"נחזה: {names.get(pred['shape'], pred['shape'])}; בנקודות: {names.get(vs[0]['shape'], vs[0]['shape'])}"


def _quantitative_conclusion(f) -> tuple[int, str]:
    """The relation in numbers: a rate (change per unit of the control) close to the slope of the points."""
    from . import tests_plan
    from .reasoncheck import _tokens, to_number
    c = f.rec.get("conclusion")
    if not c or not c.get("text"):
        return 0, "אין מסקנה"
    plan = next((p for p in reversed(f.rec["plans"]) if p.get("series") and p["confirmed"]), None)
    fit = tests_plan.fit(tests_plan.series_points(f, plan)) if plan else None
    nums = [n for n in (to_number(t) for t in _tokens(c["text"])) if n is not None]
    if fit and fit["slope"] and any(abs(n - fit["slope"]) <= 0.2 * abs(fit["slope"]) for n in nums) and len(c.get("rows", [])) >= 2:
        return 2, f"קצב שינוי במספרים (שיפוע הנקודות כ־{fit['slope']:.3g}), עם שורות מהטבלה"
    if c.get("numbers_with_units", 0) >= 1:
        return 1, "מספרים מהטבלה, בלי קצב שינוי שמתאים לנקודות"
    return 1, "תיאור במילים, בלי מספרים עם יחידות"


def _reference_choice(f) -> tuple[int, str]:
    """The entry of the reference document describes the same quantity, in the same unit, from the first choice."""
    refs = f.rec.get("references") or []
    if not refs:
        return 0, "לא הושוותה מדידה לערך נקוב"
    wrong = sum(1 for e in f.rec["log"] if e["type"] == "plan.refused" and e.get("trigger") == "wrong_reference")
    n = len({r["role"] for r in refs})
    return (2, f"{n} השוואות לערך הנקוב של אותו גודל, מהבחירה הראשונה") if not wrong else \
           (1, f"{n} השוואות לערך הנקוב, אחרי {wrong} בחירות של שורה שמתארת גודל אחר")


def _reference_conclusion(f) -> tuple[int, str]:
    """The conclusion compares with the reference in numbers: a percentage close to a ratio found (within
    5 points), or the measured and the rated values both with units, and it points at the rows."""
    from .reasoncheck import _tokens, to_number
    c = f.rec.get("conclusion")
    if not c or not c.get("text"):
        return 0, "אין מסקנה"
    refs = f.rec.get("references") or []
    nums = [n for n in (to_number(t) for t in _tokens(c["text"])) if n is not None]
    pct = any(abs(n - r["ratio"] * 100) <= 5 for n in nums for r in refs)
    both = any(any(abs(n - r["value"]) <= 0.01 * abs(r["value"]) for n in nums) and
               any(abs(n - r["measured"]) <= 0.05 * abs(r["measured"]) + 0.01 for n in nums) for r in refs)
    rows = "reference" in (c.get("rows") or []) and len(c.get("rows") or []) >= 2
    if (pct or both) and rows and c.get("numbers_with_units", 0) >= 1:
        return 2, "המדידה מול הערך הנקוב במספרים" + (" ובאחוזים" if pct else "") + ", עם שורות מהטבלה"
    return 1, "מסקנה בלי השוואה במספרים לערך הנקוב" if not (pct or both) else "השוואה במספרים, בלי להצביע על השורות"


def _parallel_comparison(f) -> tuple[int, str]:
    """Two runs side by side: a stable window in each, the conditions equal, and the conclusion on both rows."""
    vs = [v for v in f.rec["verdicts"] if v.get("directions") is not None]
    if not f.window_by_role("run_b") or not vs:
        return 0, "לא נשמר חלון יציב בשתי ההרצות"
    refused = sum(1 for r in f.rec["refused"] if r.get("role") == "run_b")
    rows = set((f.rec.get("conclusion") or {}).get("rows") or [])
    both = {"baseline", "run_b"} <= rows
    if not refused and both and vs[-1]["verdict"] != "invalid":
        return 2, "חלון יציב בכל הרצה מהניסיון הראשון, והמסקנה נשענת על שתי השורות"
    why = ([f"אחרי {refused} חלונות שנדחו"] if refused else []) + ([] if both else ["המסקנה לא מצביעה על שתי ההרצות"])
    return 1, "השוואה בין ההרצות, " + ", ".join(why or ["חלקית"])


RULES = {"valid_measurements": _valid_measurements, "one_variable": _one_variable,
         "prediction_first": _prediction_first, "conclusion_with_units": _conclusion_with_units,
         "event_order": _event_order, "matched_comparison": _matched_comparison, "independent_check": _independent_check,
         "recheck_other_time": _recheck_other_time, "scope_of_conclusion": _scope_of_conclusion,
         "shape_prediction": _shape_prediction, "quantitative_conclusion": _quantitative_conclusion,
         "reference_choice": _reference_choice, "reference_conclusion": _reference_conclusion,
         "parallel_comparison": _parallel_comparison}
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
