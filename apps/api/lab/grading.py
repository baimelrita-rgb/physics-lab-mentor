"""Suggested rubric, version 2 (improvement plan A4, L1).

Six of ten teachers in the study could not trust the old rubric: it counted actions, not whether
they were right ("חחח" got 8/8, a backwards prediction got 2, the total hid a deduction). Version 2
checks each aspect against the answer key and returns, for every cell, a score AND a short reason
the teacher can read out to a parent or an inspector. It stays a suggestion: the teacher confirms.

    aspect                     2                                  1                          0
    prediction & hypothesis    right prediction + right final     one of the two, or both    neither
                               hypothesis, no hint before it      but after a hint
    choice of check            opened a deciding channel          opened it after a hint     never opened it
                               before any hint
    evidence quality           cited readings cover every         some of them               none, or a faulty
                               evidence item of the key                                      reading taken at face value
    conclusion & recheck       supported, a reason in words       supported, but one of      not supported
                               that names what was seen, and      the two is missing
                               a recheck after the stop point

"With hint" is measured in time: only hints taken before the aspect was reached lower it, so the
legend "1 = with a hint" on the teacher's screen is true. The total is the sum minus the hint
deduction, and the same function feeds the live screen, the class view and the CSV export.
"""
from __future__ import annotations

import re

from . import brains, content
from .session import STEP_OF, Session

ASPECTS = ["השערה ותחזית", "בחירת בדיקה", "איכות ראיה", "מסקנה ובדיקה חוזרת"]

# Words that do not make a reason (improvement plan L1: "חחח" must not pass).
FILLER = {"לא", "יודע", "יודעת", "יודעים", "חחח", "חחחח", "אין", "מה", "כן", "סתם", "אולי", "ok", "אוקי",
          "lol", "בלה", "משהו", "זה", "זהו", "נו", "וואלה", "אחי", "פשוט", "כי"}
_WORD = re.compile(r"[א-תa-zA-Z0-9.]{2,}")
QUALITY_WORDS = ["חסר", "ריק", "אין נתון", "ישן", "קפוא", "לא התעדכן", "לא מתעדכן", "תקוע"]


def words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text or "") if w.lower() not in FILLER]


def is_reason(text: str) -> bool:
    """At least two real words. Used by the session to refuse a reason before it is evaluated."""
    return len(words(text)) >= 2


def _terms() -> list[str]:
    """Physics words a reason can name: channel names and glossary terms (data, not code)."""
    out = set(QUALITY_WORDS)
    for meta in content.channel_index().values():
        out.update(w for w in re.findall(r"[א-ת]{3,}", meta["name"]) if w not in ("יציאה",))
    for g in content.glossary():
        out.update(re.findall(r"[א-ת]{3,}", g["term"]))
    return sorted(out, key=len, reverse=True)


def names_what_was_seen(text: str) -> bool:
    return bool(text) and any(t in text for t in _terms())


def _hints_before(s: Session, pos: int | None) -> int:
    """Hints given before event number `pos` in the log (order, not clock: two events can share a second)."""
    if pos is None:
        return 0
    return sum(1 for e in s.events[:pos] if e["type"] == "hint.given")


def _last(s: Session, type_: str) -> int | None:
    pos = [i for i, e in enumerate(s.events) if e["type"] == type_]
    return pos[-1] if pos else None


def _first(s: Session, type_: str, **match) -> int | None:
    for i, e in enumerate(s.events):
        if e["type"] == type_ and all(e.get(k) == v for k, v in match.items()):
            return i
    return None


def is_fault_exercise(s: Session) -> bool:
    return brains.hypothesis_kind(s.key["cause"]) == "fault"


def prediction_ok(s: Session) -> bool | None:
    checks = s.prediction_checks()
    if not checks:
        return None if s.prediction is None else False
    return all(c["match"] for c in checks)


def _counts_hints(s: Session) -> bool:
    """Round 2, 3.3: a hint counts once. In a lesson with a point off per hint, it comes off the total
    only; otherwise it lowers the aspect it came before."""
    return s.hint_policy != "per_hint"


def _misconception_rejections(s: Session) -> int:
    return sum(1 for a in s.attempts if not a.get("passed") and a.get("misconception"))


def _aspect_prediction(s: Session) -> tuple[int | None, str]:
    """Round 2, 3.3: the prediction is not judged right or wrong (the screen says there is no wrong
    prediction). The aspect asks: did the group write a prediction, and how did it reach the right
    hypothesis: directly, after a contradiction in the data, after a hint, or after rejections."""
    if STEP_OF[s.state] < STEP_OF["HYPOTHESIZE"] or not s.hypothesis:
        return None, "עוד לא בחרו השערה"
    predicted = bool(s.prediction and (s.prediction.get("directions") or s.prediction.get("text")))
    p_txt = "כתבו תחזית" if predicted else "בלי תחזית"
    if s.hypothesis != s.key["cause"]:
        return 0, f"{p_txt}, השערה שגויה"
    hinted = _counts_hints(s) and _hints_before(s, _last(s, "hypothesis.chosen")) > 0
    wrong_turns = _misconception_rejections(s)
    last = _last(s, "hypothesis.chosen")
    fixed = last is not None and s.events[last].get("after_contradiction")
    if hinted:
        return 1, f"{p_txt}, השערה נכונה אחרי רמז"
    if wrong_turns >= 2:
        return 1, f"{p_txt}, השערה נכונה אחרי {wrong_turns} נימוקים שנדחו בגלל תפיסה שגויה"
    if not predicted:
        return 1, f"{p_txt}, השערה נכונה"
    if fixed:
        return 2, f"{p_txt}, תיקנו את ההשערה בעקבות סתירה בנתונים"
    return 2, f"{p_txt}, השערה נכונה"


def _aspect_check(s: Session) -> tuple[int | None, str]:
    deciding = {c for item in s.key["evidence"] for c in item["any_of"]} - set(s.ex["initial_channels"])
    if not deciding:
        # Evidence channels are on screen from the start: the check is taking a reading from one.
        evidence = {c for item in s.key["evidence"] for c in item["any_of"]}
        for r in s.readings:
            if r["channel"] in evidence:
                name = content.channel_index()[r["channel"]]["name"]
                saved = _first(s, "reading.saved", id=r["id"])
                before = (_hints_before(s, saved) == 0) if saved is not None else s.hints_used == 0
                before = before or not _counts_hints(s)
                return (2, f"שמרו קריאה של {name} לפני רמז") if before else (1, f"שמרו קריאה של {name} אחרי רמז")
        if s.attempts or STEP_OF[s.state] > STEP_OF["REASON"]:
            return 0, "לא שמרו קריאה מערוץ שמכריע בין ההשערות"
        return None, "עוד בבדיקה"
    for o in s.channel_opens:
        if o["channel"] in deciding:
            name = content.channel_index()[o["channel"]]["name"]
            if o["hints_used"] == 0 or not _counts_hints(s):
                return 2, f"פתחו את {name}" + (" לפני רמז" if o["hints_used"] == 0 else "")
            return 1, f"פתחו את {name} אחרי רמז"
    if s.attempts or STEP_OF[s.state] > STEP_OF["REASON"]:
        return 0, "לא פתחו ערוץ שמכריע בין ההשערות"
    return None, "עוד בבדיקה"


def _best_attempt(s: Session) -> dict | None:
    if not s.attempts:
        return None
    return next((a for a in s.attempts if a.get("passed")), s.attempts[-1])


def _aspect_quality(s: Session) -> tuple[int | None, str]:
    a = _best_attempt(s)
    if not a:
        return None, "עוד לא שלחו נימוק"
    if a.get("misconception") in brains.quality_misconceptions() and not a.get("passed"):
        return 0, "הסתמכו על קריאה חסרה או ישנה כאילו היא תקינה"
    total = len(s.key["evidence"])
    missing = (a.get("detail") or {}).get("missing_evidence", [])
    covered = total - len(missing)
    if not missing:
        return 2, f"הקריאות מכסות את כל {total} פריטי הראיה"
    if covered > 0:
        return 1, f"הקריאות מכסות {covered} מתוך {total} פריטי ראיה; חסר: {', '.join(missing)}"
    return 0, "הקריאות לא מכסות אף פריט ראיה"


def _aspect_conclusion(s: Session) -> tuple[int | None, str]:
    if not s.attempts:
        return None, "עוד לא שלחו נימוק"
    passed = next((a for a in s.attempts if a.get("passed")), None)
    if not passed:
        return 0, "הנימוק עוד לא נתמך בראיות"
    in_words = names_what_was_seen(passed.get("text", ""))
    # Round 2, 3.3: no point off for a step the exercise did not show (EX-05 ends at the stop point).
    no_recheck = s.ex["stop_s"] >= s.recording.duration
    rechecked = no_recheck or (any(r["t"] > s.ex["stop_s"] for r in s.readings) and s.state in ("EXIT", "CLOSED"))
    hinted = _counts_hints(s) and _hints_before(s, _first(s, "reason.evaluated", passed=True)) > 0
    lacking = [x for x, ok in (("נימוק שמתאר את מה שנמדד", in_words), ("בדיקה חוזרת", rechecked)) if not ok]
    if lacking:
        return 1, "נתמך, חסר: " + " ו".join(lacking)
    if hinted:
        return 1, "נימוק נתמך אחרי רמז" + ("" if no_recheck else ", ובדיקה חוזרת")
    return 2, "נימוק נתמך שמתאר את מה שנמדד" + (" (בתרגיל הזה אין בדיקה חוזרת)" if no_recheck else ", ובדיקה חוזרת")


def rubric_detail(s: Session) -> list[dict]:
    """[{score, why}] per aspect, in ASPECTS order."""
    out = []
    for f in (_aspect_prediction, _aspect_check, _aspect_quality, _aspect_conclusion):
        score, why = f(s)
        out.append({"score": score, "why": why})
    return out


def rubric(s: Session) -> list[int | None]:
    return [x["score"] for x in rubric_detail(s)]


def deduction(s: Session, policy: str) -> int:
    return s.hint_sources.count("student") if policy == "per_hint" else 0


def total(scores: list[int | None], s: Session, policy: str) -> dict:
    """The total as the teacher sees it, with its working: {sum, deduction, total, formula}."""
    raw = sum(x for x in scores if x is not None)
    d = deduction(s, policy)
    t = max(0, raw - d)
    formula = (f"{raw} − רמז 1 = {t}" if d == 1 else f"{raw} − {d} רמזים = {t}") if d else f"{t}"
    return {"sum": raw, "deduction": d, "total": t, "formula": formula}
