"""The teacher's side of an inquiry flow (docs/22, teacher screens; docs/23, stage 8).

    card(f)      one group on the live screen: phase, time in phase, what waits for the teacher
    detail(f)    the drawer: the timeline in three streams, early marks and corrections, abilities as a rubric
    act(f, ...)  what the teacher may do: message, stop and explain, resume, hint, answer a hand or a problem,
                 approve a gate of the archetype, end with missing information, scaffolds, confirm abilities
    csv_rows     the lesson's grades (by group, by student) for the gradebook

Nothing here names a station, a channel or an exercise: phases, roles and gates come from the content.
"""
from __future__ import annotations

import os

from .. import abilities, brains, measure, tests_plan
from .session import FlowError, FlowSession

STUCK_S = float(os.environ.get("STUCK_SECONDS", "300"))   # a group in one phase longer than this is flagged (the same setting as before)

STREAM = {"student": "התלמידים", "mentor": "המנטור", "teacher": "המורה", "run": "העמדה"}


WELLBEING = {
    "hazard": ("סכנה בעמדה", "גשו לעמדה מיד."),
    "distress": ("פנייה שהמורה צריך/ה לראות", "קראו את הפנייה ושוחחו עם הקבוצה בשקט."),
    "offensive": ("שפה פוגענית", "שוחחו עם הקבוצה."),
    "struggling": ("קבוצה מתקשה", "גשו לקבוצה או שלחו רמז."),
}


def _phase_title(f: FlowSession, key: str) -> str:
    return f.phase_cfg(key).get("title", key)


def phase_durations(f: FlowSession, now: float) -> dict[str, float]:
    """Seconds the group spent in each phase, from its own log (a loop back adds to the phase again). The clock
    stops when the group ended; `now` is for a group still working (the class report passes the last action
    of a closed lesson)."""
    out: dict[str, float] = {}
    entered, phase = None, None
    for e in f.rec["log"]:
        if e["type"] == "phase.entered":
            if entered is not None:
                out[phase] = out.get(phase, 0) + e["at"] - entered
            entered, phase = e["at"], e.get("to")
        elif e["type"] in ("flow.done", "flow.ended_open") and entered is not None:
            out[phase] = out.get(phase, 0) + e["at"] - entered
            entered = None
    if entered is not None:
        out[phase] = out.get(phase, 0) + max(0.0, now - entered)
    return out


def phase_titles(exercise_id: str) -> list[str]:
    """The active phases of an exercise, by title: the "steps" of an inquiry lesson on the teacher's screens."""
    from .session import PHASES
    from . import loader
    ex = loader.exercise(exercise_id)
    a = loader.archetype(ex["archetype"])
    out = []
    for p in PHASES:
        cfg = {**(a["phases"].get(p) or {}), **((ex.get("phases") or {}).get(p) or {})}
        if cfg.get("active"):
            out.append(cfg.get("title", p))
    return out


def phase_entered_at(f: FlowSession) -> float:
    return max((e["at"] for e in f.rec["log"] if e["type"] == "phase.entered"), default=f.created)


def _gates(rule) -> list[str]:
    """The teacher_ok gates a rule names (all/any/not trees of closed predicates)."""
    if isinstance(rule, dict):
        if "teacher_ok" in rule:
            return [rule["teacher_ok"]]
        return [g for v in rule.values() for g in _gates(v)]
    if isinstance(rule, list):
        return [g for v in rule for g in _gates(v)]
    return []


def pending_gates(f: FlowSession) -> list[str]:
    if f.rec["ended"]:
        return []
    ok = f.rec.get("teacher_ok") or {}
    return [g for g in _gates(f.phase_cfg(f.phase).get("advance_when")) if not ok.get(g)]


def unmapped(f: FlowSession) -> list[str]:
    """Explanations the deterministic mapping did not recognise: for the teacher to read (never graded)."""
    last = f.rec["hypotheses"][-1]["items"] if f.rec["hypotheses"] else []
    return [h["text"] for h in last if not h.get("code")]


# ---------------------------------------------------------------- the timeline
def _describe(f: FlowSession, e: dict) -> str | None:
    t, g = e["type"], e.get
    if t == "phase.entered":
        return f"שלב חדש: {_phase_title(f, g('to'))}"
    if t == "task.signals":
        return "בחרו אותות: " + ", ".join(f.role_name(r) for r in g("signals") or []) + (f" · {g('reason')}" if g("reason") else "")
    if t == "capture.saved":
        when = f"שניות {g('t0'):.0f}–{g('t1'):.0f}" if g("t0") is not None else f"שנייה {g('t', 0):.1f}"
        return f"נשמרה מדידה: {f.row_label(g('role'))} ({when})"
    if t == "capture.refused":
        when = f"שניות {g('t0'):.0f}–{g('t1'):.0f}" if g("t0") is not None else f"שנייה {g('t', 0):.1f}"
        return f"מדידה נדחתה: {f.row_label(g('role'))} ({when}) · " + "; ".join(g("reasons") or [])
    if t == "reveal" and g("record"):
        action = {"record": g("record")}
        doc = tests_plan.record_doc(f, action)
        return (f"{'בדיקה חוזרת' if g('recheck') else doc.get('name', '')} של {measure.channel_meta(f.station, g('channel'))['name']} "
                f"(שנייה {g('t', 0):.1f}): {tests_plan.record_text(f, action, g('quality'), g('age') or 0.0)} · "
                f"תחזית: {doc.get('categories', {}).get(g('expect'), g('expect'))}")
    if t == "reveal":
        name = measure.channel_meta(f.station, g("channel"))["name"]
        sname = measure.channel_meta(f.station, tests_plan.instrument_station_channel(f.station, g("channel")) or g("channel"))["name"]
        return (f"{'בדיקה חוזרת' if g('recheck') else 'מקור עצמאי'}: {name} {measure.fmt(f.station, g('channel'), g('value'))}, "
                f"{sname} בעמדה {measure.fmt(f.station, g('channel'), g('station_value'))} (שנייה {g('t', 0):.1f})")
    if t == "recheck.refused":
        return "בדיקה חוזרת נדחתה: " + "; ".join(g("reasons") or [])
    if t == "conclusion.overclaim":
        return "המסקנה רחבה ממה שנמדד: " + ", ".join(g("words") or [])
    if t == "predict":
        return f"תחזית: {g('text')}" + (f" · צורה: {f.shape_names().get(g('shape'), g('shape'))}" if g("shape") else "")
    if t == "series.value":
        return f"סדרה: נקבע ערך {g('index', 0) + 1} ({g('value'):g})"
    if t == "hypotheses.saved":
        items = g("items") or []
        lead = g("leading")
        return "הסברים: " + " · ".join(("★ " if i == lead else "") + h["text"] for i, h in enumerate(items))
    if t == "plan.refused":
        return "הצעת בדיקה נדחתה: " + "; ".join(g("reasons") or [])
    if t == "plan.saved" and g("reveal"):
        rv = g("reveal")
        return f"הצעת בדיקה: {measure.channel_meta(f.station, rv['channel'])['name']}, שנייה {rv['t']:.1f}" + \
            (f" · תחזית: {g('prediction')}" if g("prediction") else "")
    if t == "plan.saved" and g("reference"):
        rf = g("reference")
        e = tests_plan.reference_entry(f.station, rf.get("doc", ""), rf["entry"]) or {}
        return f"הצעת השוואה: {f.role_name(rf['role'])} בשורה ״{f.row_label(rf['row'])}״ מול {e.get('name', rf['entry'])}"
    if t == "plan.saved" and g("runs"):
        rn, names = g("runs"), f.direction_names()
        return f"תחזית ל{rn['label']}: " + ", ".join(f"{f.role_name(r)} {names.get(d, d)}" for r, d in (rn.get("directions") or {}).items())
    if t == "reference":
        names = f.reference_names()
        return (f"השוואה ללוחית: {f.role_name(g('role'))} {g('ratio', 0) * 100:.0f}% מהערך הנקוב, {names.get(g('category'), g('category'))}"
                f" (תחזית: {names.get(g('expect'), g('expect'))})")
    if t == "plan.saved" and g("series"):
        sr = g("series")
        return f"הצעת סדרה: {', '.join(f'{v:g}' for v in sr['values'])}" + (f" · {g('prediction')}" if g("prediction") else "")
    if t == "plan.saved":
        ctl = f.station.get("controls") or {}
        return "הצעת בדיקה: " + ", ".join(f"{(ctl.get(k) or {}).get('label', k)} ← {v}" for k, v in (g("changes") or {}).items()) \
            if g("changes") else "הצעת בדיקה: המתנה ותצפית"
    if t == "test.run":
        return "הבדיקה רצה"
    if t == "verdict" and g("kind") == "reference":
        return None                         # the comparison line above says it
    if t == "verdict" and g("kind") == "runs":
        return {"matches": "הכיוונים שנחזו אומתו", "not_yet": "חלק מהכיוונים שונים מהתחזית"}.get(g("verdict"), "ההשוואה לא תקפה")
    if t == "verdict" and g("shape"):
        return {"matches": "הצורה אומתה", "not_yet": "הנקודות בצורה אחרת מהתחזית"}.get(g("verdict"), "הסדרה לא תקפה") + \
            f": {f.shape_names().get(g('shape'), g('shape'))}"
    if t == "verdict":
        return {"matches": "התחזית אומתה", "not_yet": "התחזית טרם אומתה", "invalid": "הבדיקה לא תקפה"}.get(g("verdict"), g("verdict"))
    if t == "conclusion":
        return f"מסקנה{'' if g('ok') else ' (חסרה)'}: {g('text')}"
    if t == "transfer":
        return f"שאלת העברה{'' if g('good') else ' (ניסיון נוסף)'}: {g('text')}"
    if t == "extension":
        return f"שאלת הרחבה: {g('value'):g} ({'נכון' if g('correct') else 'לא נכון'})"
    if t == "loop":
        return f"חזרו לשלב: {_phase_title(f, g('to', '')) if g('to') else ''}".strip()
    if t == "hint":
        return f"רמז {g('level', '')}: {g('text')}"
    if t == "teacher.hint":
        return f"רמז מהמורה: {g('text')}"
    if t == "ask":
        return f"שאלה למנטור: {g('text')}"
    if t == "mentor.said":
        return g("text") if g("trigger") not in (None, "None", "ask") else None      # phase prompts are in the phase line
    if t == "hand":
        return ("ביקשו את המורה" + (f": {g('reason')}" if g("reason") else "")) if g("raised") else "ביטלו את הבקשה למורה"
    if t == "problem":
        return {"danger": "דיווחו על סכנה בעמדה", "tablet": "דיווחו על תקלה בטאבלט"}.get(g("kind"), "דיווחו על בעיה בעמדה") + (f": {g('text')}" if g("text") else "")
    if t == "wellbeing":
        return f"פנייה שהמורה צריך/ה לראות: {g('text')}"
    if t == "flow.done":
        return "התרגיל הושלם"
    if t == "safety.ack":
        return "אישרו את תדריך הבטיחות"
    if t == "task.unrecorded":
        return "בחרו אות שלא נמצא בהקלטה וקיבלו הסבר: " + ", ".join(f.role_name(r) for r in g("signals") or [])
    if t == "roles.swap":
        return "החליפו תפקידים (מפעיל/ה ומתעד/ת)"
    if t == "student.resumed":
        return "המשיכו בטאבלט אחר"
    if t.startswith("station."):
        return g("text")
    if t in ("teacher.renamed", "teacher.merged", "teacher.members"):
        return g("text")
    if t == "flow.ended_open":
        return f"סיום עם מידע חסר: {g('missing')}"
    if t.startswith("teacher."):
        return g("text") or TEACHER_WORDS.get(t, t)
    return None


TEACHER_WORDS = {"teacher.paused": "המורה עצר/ה להסבר", "teacher.resumed": "המורה המשיך/ה את הניסוי",
                 "teacher.hand_done": "המורה טיפל/ה בבקשה", "teacher.problem_done": "המורה טיפל/ה בבעיה",
                 "teacher.trigger": "המורה הפעיל/ה אירוע", "teacher.approved": "המורה אישר/ה",
                 "teacher.ended_open": "המורה סיים/ה עם מידע חסר", "teacher.scenario": "המורה פתח/ה תרחיש בדיקה נוסף", "teacher.level": "המורה שינה/תה את רמת הכיתה", "teacher.scaffolds": "המורה שינה/תה עזרים",
                 "teacher.abilities": "המורה אישר/ה את היכולות", "teacher.locked": "הציון ננעל",
                 "teacher.moved_done": "המורה בדק/ה את המעבר לטאבלט אחר"}


def _stream(e: dict) -> str:
    if e["type"].startswith("teacher.") or e.get("by") == "teacher":
        return "teacher"
    if e.get("by") == "mentor" or e["type"] in ("hint", "mentor.said"):
        return "mentor"
    if e.get("by") == "system" or e["type"] in ("test.run", "verdict"):
        return "run"
    return "student"


def timeline(f: FlowSession) -> list[dict]:
    """The group's story in three streams (students, mentor, teacher; and the station's run). An early attempt
    that was refused is marked "early" and the attempt that fixed it "correction", so the teacher sees both."""
    out, open_refusals, hyp_n = [], {}, 0
    for e in f.rec["log"]:
        text = _describe(f, e)
        if not text:
            continue
        mark = None
        if e["type"] == "capture.refused":
            mark = "early"
            open_refusals[("capture", e.get("role"))] = True
        elif e["type"] == "capture.saved" and open_refusals.pop(("capture", e.get("role")), None):
            mark = "correction"
        elif e["type"] in ("plan.refused", "recheck.refused", "conclusion.overclaim"):
            mark = "early"
            open_refusals[("plan", None)] = True
        elif e["type"] == "plan.saved" and open_refusals.pop(("plan", None), None):
            mark = "correction"
        elif e["type"] == "hypotheses.saved":
            hyp_n += 1
            mark = "correction" if hyp_n > 1 else None
        elif e["type"] == "verdict" and e.get("verdict") != "matches":
            mark = "early"
        st = _stream(e)
        out.append({"at_s": int(e["at"] - f.created), "t_run": e.get("t_run"), "type": e["type"], "stream": st,
                    "stream_label": STREAM[st], "phase": _phase_title(f, e.get("phase") or f.phase), "text": text, "mark": mark})
    return out


# ---------------------------------------------------------------- abilities as a rubric
def rubric(f: FlowSession) -> dict:
    sug = abilities.suggest(f)
    conf = f.rec.get("teacher_abilities") or {}
    scores = conf.get("scores") or {}
    items = [{**a, "confirmed": scores.get(a["id"]), "levels": abilities.texts().get(a["id"], {}).get("levels", [])} for a in sug]
    final = [x["confirmed"] if x["confirmed"] is not None else x["score"] for x in items]
    total = None if any(v is None for v in final) else sum(final)
    return {"items": items, "out_of": 2 * len(items), "total": total, "confirmed": bool(scores),
            "note": conf.get("note", ""), "locked": bool(conf.get("locked"))}


# ---------------------------------------------------------------- views
def card(f: FlowSession, index: int) -> dict:
    phases = f.active_phases()
    in_phase = int(f.clock() - phase_entered_at(f))
    hand, problem = f.rec.get("hand"), f.rec.get("problem")
    alerts = []
    if problem and problem.get("kind") == "danger":
        alerts.append({"kind": "hazard", "title": "סכנה בעמדה", "text": f"{f.label}: {problem.get('text') or 'דווחה סכנה'}",
                       "suggest": "גשו לעמדה. הניסוי עצור עד שתסמנו שטיפלתם."})
    elif problem:
        alerts.append({"kind": "problem", "title": "בעיה בעמדה", "text": f"{f.label}: {problem.get('text') or 'דווחה בעיה'}",
                       "suggest": "גשו לעמדה כשתתפנו."})
    if hand and hand.get("raised"):
        alerts.append({"kind": "hand", "title": "מבקשים את המורה", "text": f"{f.label}: {hand.get('reason') or 'בלי סיבה'}",
                       "suggest": "גשו לקבוצה, ואז סמנו שטיפלתם."})
    for e in f.rec["log"]:
        if e["type"] == "wellbeing" and e["at"] > (f.rec.get("wellbeing_seen") or 0):
            kind = e.get("kind") or "distress"
            if kind == "hazard" and problem and problem.get("kind") == "danger":
                continue                                   # the same report, already on the card
            title, suggest = WELLBEING.get(kind, WELLBEING["distress"])
            alerts.append({"kind": kind, "title": title, "text": f"{f.label}: {e.get('text', '')}", "suggest": suggest})
    gates = pending_gates(f)
    if gates:
        alerts.append({"kind": "approve", "title": "ממתינים לאישור המורה", "text": f"{f.label}: {', '.join(gates)}",
                       "suggest": "פתחו את יומן הקבוצה ואשרו."})
    ch = f.ex.get("change") or {}
    if ch.get("by") == "teacher" and "await_change" in f.step_types() and not f.engine.triggers:
        log = next((e.get("log", "") for e in f.engine.teacher_events() if e["id"] == ch.get("event")), "")
        alerts.append({"kind": "trigger", "title": "ממתינים לאירוע מהמורה", "text": f"{f.label}: {log or ch.get('event', '')}",
                       "suggest": "כשתרצו, הפעילו את האירוע מיומן הקבוצה (״הפעלה״).", "event": ch.get("event")})
    tr = f.rec.get("transfer") or {}
    if not f.rec["ended"] and f.rec.get("transfer_tries", 0) >= 2 and not tr.get("accepted"):
        alerts.append({"kind": "struggling", "title": "שאלת ההעברה בלי נימוק",
                       "text": f"{f.label}: {f.rec['transfer_tries']} ניסיונות. התשובה האחרונה: {tr.get('text', '')}",
                       "suggest": "גשו לקבוצה ושאלו איך הם היו בודקים: מה משנים ומה משאירים קבוע."})
    st = f.rec.get("station") or {}
    if st.get("sent") and f.station_pending():
        bad = [r["display"] or r["name"] for r in f.station_readings() if not r["match"]]
        alerts.append({"kind": "station", "title": "העמדה מוכנה לאישור",
                       "text": f"{f.label}: " + (f"לא תואם: {', '.join(bad)}" if bad else "כל הקריאות תואמות"),
                       "suggest": "גשו לעמדה, בדקו את ההגדרה ואשרו בכרטיס הקבוצה."})
    moved = f.rec.get("moved")
    if moved and not f.rec["ended"]:
        alerts.append({"kind": "moved", "title": "עברו לטאבלט אחר", "text": f"{f.label}: הקבוצה המשיכה בטאבלט אחר, והטאבלט הקודם נותק",
                       "suggest": "ודאו שזו אותה קבוצה. אם מישהו נכנס בשם של קבוצה אחרת, שנו את שם הקבוצה או אחדו."})
    if not f.rec["ended"] and not f.rec.get("paused") and in_phase > STUCK_S:
        alerts.append({"kind": "stuck", "title": "תקועים בשלב", "text": f"{f.label}: {in_phase // 60} דקות ב{_phase_title(f, f.phase)}",
                       "suggest": "שלחו רמז או גשו לקבוצה."})
    kinds = {a["kind"] for a in alerts}
    urgency = -2 if kinds & {"hazard", "distress"} else 0 if kinds & {"hand", "approve", "offensive", "struggling", "station"} \
        else 1 if kinds & {"stuck", "problem", "moved"} else 2
    last_hyp = f.rec["hypotheses"][-1] if f.rec["hypotheses"] else None
    lead = last_hyp["items"][last_hyp["leading"]]["text"] if last_hyp and last_hyp.get("leading") is not None else None
    hints = list(f.hints)
    n = f.hints_used()
    r = rubric(f)
    return {"kind": "flow", "id": f.id, "label": f.label, "members": f.members, "index": index,
            "phase": f.phase, "phase_label": _phase_title(f, f.phase), "phase_n": phases.index(f.phase) + 1 if f.phase in phases else 0,
            "phases_total": len(phases), "step": (phases.index(f.phase) if f.phase in phases else 0) + (1 if f.rec["ended"] else 0),
            "state": "CLOSED" if f.rec["ended"] else "WORKING", "stage": _phase_title(f, f.phase), "seconds_in_state": in_phase,
            "paused": bool(f.rec.get("paused")), "ended": f.rec["ended"], "finished": bool(f.rec["ended"]),
            "hand_since": int(f.clock() - hand["at"]) if hand and hand.get("raised") else None, "problem": problem,
            "hypothesis_label": lead, "unmapped": unmapped(f), "early_marks": len(f.rec["refused"]) +
            sum(1 for e in f.rec["log"] if e["type"] == "plan.refused"),
            "verdict": f.rec["verdicts"][-1]["verdict"] if f.rec["verdicts"] else None,
            "hints_used": n, "quota": f.hint_quota, "hints_total": len(hints), "can_hint": not f.rec["ended"] and n < len(hints),
            "next_hint": f._fill(hints[n]) if n < len(hints) else None, "gates": gates,
            "mentor": (f.rec.get("mentor") or {}).get("text"), "alerts": alerts, "urgency": urgency,
            "flag": alerts[0]["title"] if alerts else None, "simple": f.simple, "note": f.rec.get("teacher_note", ""),
            "briefing": "pending" if f.briefing_pending() else "done" if f.rec.get("safety_ack") else None,
            "station": None if not f.station_items() else {
                "state": "approved" if st.get("approved") else "sent" if st.get("sent") else "todo",
                "readings": f.station_readings(), "returned": st.get("returned")},
            "roles": None if f.roles() is None else {**f.roles(), "swapped": f.swapped_for_verify()},
            "abilities_total": r["total"], "abilities_out_of": r["out_of"], "confirmed": r["confirmed"], "locked": r["locked"],
            "scaffolds": f.scaffolds(),
            "misconceptions": [{"id": m, "label": brains.knowledge()["misconceptions"][m]["short"]} for m in misconceptions(f)]}


def detail(f: FlowSession) -> dict:
    """The drawer (teacher only: it has the key)."""
    hyps = brains.knowledge()["hypotheses"]
    key = f.ex.get("key") or {}
    return {**card(f, 0), "exercise": f.exercise_id, "title": f.ex.get("title", ""), "now": round(f.engine.now(), 3),
            "key": key, "key_label": (hyps.get(key.get("cause", "")) or {}).get("label", ""),
            "timeline": timeline(f), "rubric": rubric(f), "abilities": abilities.suggest(f), "log": f.rec["log"],
            "events": f.engine.events("teacher"), "teacher_events": f.engine.teacher_events(), "scenarios": scenarios(f),
            "hypotheses": f.rec["hypotheses"], "conclusion": f.rec.get("conclusion"), "transfer": f.rec.get("transfer"),
            "extension": f.rec.get("extension"), "open_missing": f.rec.get("open_missing"), "discussion": discussion(f)["texts"], "scaffold_keys": sorted({k for lv in (f.archetype.get("scaffolds") or {}).values() for k in (lv or {})})}


# ---------------------------------------------------------------- what the teacher does
def _teacher_says(f: FlowSession, text: str, label: str = "הודעה מהמורה"):
    f.rec["mentor"] = {"text": text, "trigger": "teacher", "move": "teacher", "label": label,
                       "why": "המורה כתב/ה לכם את ההודעה הזו.", "source": "teacher", "source_label": "המורה"}


def act(f: FlowSession, name: str, data: dict, by: str = "teacher") -> None:
    text = " ".join(str(data.get("text", "")).split())[:300]
    log = lambda t, **kw: f._log(t, by="teacher", origin="teacher", teacher=by, **kw)   # noqa: E731
    if name == "message":
        if not text:
            raise FlowError(["כתבו הודעה"])
        _teacher_says(f, text)
        log("teacher.message", text=f"הודעת מורה: {text}")
        if data.get("hold"):
            act(f, "pause", {}, by)
    elif name == "pause":                     # "stop and explain": the run holds, the tablet says why
        f.rec["paused"] = True
        f.sync_clock()
        if not text and not (f.rec.get("mentor") or {}).get("trigger") == "teacher":
            _teacher_says(f, "המורה עצר/ה את הניסוי. הסבירו למורה מה עשיתם ולמה.", "עצרו והסבירו")
        log("teacher.paused")
    elif name == "station_approve":           # the teacher checked the group's setup at the station
        if not f.station_items():
            raise FlowError(["בשיעור הזה אין הכנת עמדה"])
        f.rec.setdefault("station", {})["approved"] = f.clock()
        f.sync_clock()
        _teacher_says(f, "המורה אישר/ה את הכנת העמדה. אפשר להתחיל.", "העמדה אושרה")
        log("station.approved", text="המורה אישר/ה את הכנת העמדה")
    elif name == "station_return":            # back to the group, with what to fix
        st = f.rec.setdefault("station", {})
        if not f.station_items() or st.get("approved"):
            raise FlowError(["אין הכנת עמדה שמחכה לאישור"])
        st.update(sent=None, returned=text or "בדקו שוב את ההגדרה של העמדה")
        _teacher_says(f, f"המורה ביקש/ה לבדוק שוב את העמדה: {st['returned']}", "בדקו שוב את העמדה")
        log("station.returned", text=f"המורה החזיר/ה את הכנת העמדה: {st['returned']}")
    elif name == "resume":
        f.rec["paused"] = False
        f.sync_clock()
        f._say(None)
        log("teacher.resumed")
    elif name == "hint":                      # a ladder hint counts against the quota but skips the gap
        if text:                              # the teacher's own words do not use up a step of the ladder
            log("teacher.hint", text=text)
            _teacher_says(f, text, "רמז מהמורה")
            return
        hints = list(f.hints)
        n = f.hints_used()
        if n >= len(hints):
            raise FlowError(["הקבוצה קיבלה את כל הרמזים. אפשר לכתוב רמז משלכם"])
        body = f._fill(hints[n])
        f._log("hint", by="teacher", origin="teacher", level=n + 1, text=body)
        _teacher_says(f, body, "רמז מהמורה")
    elif name == "moved_done":
        f.rec["moved"] = None
        log("teacher.moved_done")
    elif name == "note":                      # a note about the group, without touching the grade
        f.rec["teacher_note"] = text
        log("teacher.note", text=f"פתק מורה: {text}" if text else "הפתק נמחק")
    elif name == "simple":                    # the simple display for this group (large text, short wording)
        f.simple = bool(data.get("on", not f.simple))
        log("teacher.simple", text="תצוגה פשוטה הופעלה" if f.simple else "תצוגה פשוטה בוטלה")
    elif name == "hand_done":
        f.rec["hand"] = None
        log("teacher.hand_done")
    elif name == "problem_done":
        f.rec["problem"] = None
        f.rec["wellbeing_seen"] = f.clock()        # the teacher was at the station: what was written there is read
        f.sync_clock()
        log("teacher.problem_done")
    elif name == "concern_done":
        f.rec["wellbeing_seen"] = f.clock()
        log("teacher.concern_done", text="המורה קרא/ה את הפנייה")
    elif name == "approve":
        gate = str(data.get("gate", ""))
        if gate not in pending_gates(f):
            raise FlowError(["אין אישור שממתין בשלב הזה"])
        f.rec.setdefault("teacher_ok", {})[gate] = True
        log("teacher.approved", text=f"המורה אישר/ה: {gate}", gate=gate)
        f._advance()
    elif name == "end_open":                  # the teacher closes the exercise with what is missing (document 3)
        if f.rec["ended"]:
            raise FlowError(["התרגיל כבר הסתיים"])
        if not text:
            raise FlowError(["כתבו מה חסר כדי להכריע"])
        f.rec["ended"], f.rec["open_missing"] = "open", text
        f.sync_clock()
        log("teacher.ended_open", text=f"המורה סיים/ה עם מידע חסר: {text}")
    elif name == "scenario":                  # an additional test scenario (document 3; docs/21 section 11)
        open_scenario(f, str(data.get("scenario", "")), by)
    elif name == "scaffolds":
        allowed = {k for lv in (f.archetype.get("scaffolds") or {}).values() for k in (lv or {})}
        f.scaffold_override = {k: bool(v) for k, v in (data.get("scaffolds") or {}).items() if k in allowed}
        log("teacher.scaffolds")
    elif name == "abilities":
        if (f.rec.get("teacher_abilities") or {}).get("locked"):
            raise FlowError(["הציון נעול"])
        ids = [a["id"] for a in abilities.suggest(f)]
        scores = data.get("scores") or {}
        if set(scores) != set(ids) or any(v not in (0, 1, 2) for v in scores.values()):
            raise FlowError(["צריך ציון 0, 1 או 2 לכל יכולת"])
        suggested = {a["id"]: a["score"] for a in abilities.suggest(f)}
        if not text and any(int(scores[k]) != suggested.get(k) for k in ids):
            raise FlowError(["ציון ששונה מההצעה צריך הערה קצרה: למה"])
        f.rec["teacher_abilities"] = {"scores": {k: int(scores[k]) for k in ids}, "note": text, "locked": False, "at": f.clock()}
        log("teacher.abilities", text=f"המורה אישר/ה את היכולות ({sum(scores.values())} מתוך {2 * len(ids)})")
    elif name == "confirm_suggested":         # take the suggestion as it is, when it is complete
        sug = abilities.suggest(f)
        if any(a["score"] is None for a in sug):
            raise FlowError(["עוד לא ניתן לשפוט את כל היכולות"])
        act(f, "abilities", {"scores": {a["id"]: a["score"] for a in sug}, "text": text}, by)
    elif name == "lock":
        ta = f.rec.get("teacher_abilities")
        if not ta:
            raise FlowError(["אשרו את היכולות לפני הנעילה"])
        ta["locked"] = bool(data.get("locked", True))
        log("teacher.locked", text="הציון ננעל" if ta["locked"] else "הנעילה בוטלה")
    else:
        raise FlowError([f"פעולת מורה לא מוכרת: {name}"])


# ---------------------------------------------------------------- an additional test scenario
SCENARIO_PHASES = ("test", "verify", "conclude")
SCENARIO_SAYS = "נפתח תרחיש בדיקה נוסף. חכו שהערכים יתייצבו, ותכננו בדיקה בתנאים החדשים: מה תשנו, מה יישאר קבוע ומה אתם מצפים לראות?"


def scenarios(f: FlowSession) -> list[dict]:
    """The exercise's additional scenarios (`extra_scenarios`, data), for the teacher: whether each can be
    opened now, and why not."""
    used = {x["id"] for x in f.rec.get("extra", [])}
    late = f.rec["ended"] or f.phase not in SCENARIO_PHASES or "test" not in f.active_phases()
    out = []
    for sid, sc in (f.ex.get("extra_scenarios") or {}).items():
        why = "התרחיש כבר נפתח" if sid in used else \
            "אפשר לפתוח אחרי שהקבוצה בחרה הסבר מוביל, ועד שהתרגיל מסתיים" if late else ""
        out.append({"id": sid, "title": sc.get("title", sid), "note": sc.get("note", ""), "can": not why, "why": why})
    return out


def open_scenario(f: FlowSession, sid: str, by: str = "teacher") -> None:
    """The teacher opens an additional scenario: a change of controls (a simulation, or a recording with a
    recorded branch for it) or a recorded continuation only the teacher can open. The group goes back to
    planning a test in the new conditions; what it recorded so far stays."""
    from ..run.engine import ActionError
    sc = (f.ex.get("extra_scenarios") or {}).get(sid)
    if sc is None:
        raise FlowError(["אין תרחיש כזה בתרגיל"])
    why = next(x["why"] for x in scenarios(f) if x["id"] == sid)
    if why:
        raise FlowError([why])
    log = f"המורה פתח/ה תרחיש בדיקה נוסף: {sc.get('title', sid)}"
    try:
        if sc.get("branch"):
            t = f.engine.jump(sc["branch"], by="teacher", log=sc.get("log") or "תרחיש בדיקה נוסף")
        else:
            t = f.engine.apply(dict(sc.get("set") or {}), by="teacher", log=sc.get("log") or "תרחיש בדיקה נוסף")
    except ActionError as e:
        raise FlowError(e.reasons)
    f.rec.setdefault("extra", []).append({"id": sid, "t": t, "at": f.clock(), "phase": f.phase})
    if f.rec["runs"]:
        f.rec["runs"][-1]["looped"] = True            # the last test is done: a new one is needed
    if f.rec.get("conclusion"):                      # a conclusion from before the new conditions is not the last word
        f.rec["conclusion"], f.rec["transfer"], f.rec["transfer_tries"] = None, None, 0
    f._log("teacher.scenario", by="teacher", origin="teacher", teacher=by, scenario=sid, text=log)
    f._enter("test")
    _teacher_says(f, f._fill(sc.get("student_text") or SCENARIO_SAYS), "תרחיש בדיקה נוסף")


# ---------------------------------------------------------------- the class discussion (projector)
def discussion(f: FlowSession) -> dict:
    """What the teacher can put on the projector from an inquiry group (docs/23, stage 10; plan U12): the
    explanation it led with, its conclusion and its transfer answer, with its last saved measurements. No
    name of the group or of its students."""
    lead = None
    for h in reversed(f.rec["hypotheses"]):
        i = h.get("leading")
        if i is not None and i < len(h["items"]):
            it = h["items"][i]
            lead = it.get("text", "") + (f" (צפוי: {it['expect']})" if it.get("expect") else "")
            break
    texts = [{"kind": k, "title": t, "text": x} for k, t, x in (
        ("hypothesis", "ההסבר המוביל", lead),
        ("conclusion", "המסקנה", (f.rec.get("conclusion") or {}).get("text")),
        ("transfer", "שאלת ההעברה", (f.rec.get("transfer") or {}).get("text"))) if x]
    rows = sorted(f.rec["windows"] + f.rec["snapshots"], key=lambda r: r.get("t0", r.get("t", 0.0)))[-2:]
    readings = []
    for r in rows:
        vals = r.get("channels") or r.get("values") or {}
        for c in [c for c in vals if measure.channel_meta(f.station, c).get("kind") == "continuous"][:3]:
            v = vals.get(c)
            if not v:
                continue
            meta = measure.channel_meta(f.station, c)
            val = v.get("mean", v.get("value"))
            readings.append({"name": f"{meta.get('name', c)} · {f.row_label(r['role'])}", "t": round(r.get("t0", r.get("t", 0.0)), 1),
                             "value": val if isinstance(val, (int, float)) else None, "unit": meta.get("unit", "")})
    return {"texts": texts, "hypothesis": lead or "", "readings": readings[:6]}


# ---------------------------------------------------------------- misconceptions (docs/23, stage 10)
def _led(f: FlowSession) -> list[str]:
    """The codes the group put first, in order (each saved set of explanations with a leading one)."""
    out = []
    for h in f.rec["hypotheses"]:
        i = h.get("leading")
        code = h["items"][i].get("code") if i is not None and i < len(h["items"]) else None
        if code:
            out.append(code)
    return out


def misconceptions(f: FlowSession) -> list[str]:
    """For the teacher's reports, as for the recording exercises: an explanation the group led with that the
    exercise's cause names as a confusion (brain 1: hypotheses.<cause>.confusions), and the detection rules of
    brain 1 (detect_if / ignore_if) read from the group's work. No code or channel is named here."""
    kn = brains.knowledge()
    rules = kn["misconceptions"]
    led = _led(f)
    roles = set(f.rec.get("signals") or [])
    checks = {"hypothesis": lambda v: v in led, "hypothesis_not": lambda v: v not in led[-1:],
              "role_cited": lambda v: v in roles, "role_not_open": lambda v: v not in roles}
    holds = lambda rule: bool(rule) and all(k in checks and checks[k](v) for k, v in rule.items())
    conf = (kn["hypotheses"].get((f.ex.get("key") or {}).get("cause", "")) or {}).get("confusions") or {}
    out = []
    for code in led:
        m = conf.get(code)
        if m and m in rules and m not in out and not holds(rules[m].get("ignore_if") or {}):
            out.append(m)
    for m, v in rules.items():
        if m not in out and holds(v.get("detect_if") or {}):
            out.append(m)
    return out


# ---------------------------------------------------------------- the gradebook
def csv_rows(flows: list[FlowSession], by: str, names: dict[str, str], lesson, active: set | None = None) -> list[list]:
    """Rows of the lesson's CSV for inquiry exercises: abilities instead of the old rubric (same 0–2 scale)."""
    if not flows:
        return []
    titles = [a["title"] for a in abilities.suggest(flows[0])]
    out_of = 2 * len(titles)
    end = {"done": "הושלם", "open": "הסתיים עם מידע חסר", None: "לא הסתיים"}
    lvl = brains.level_tag(lesson.level)["level_label"]           # docs/20, B1: the level the lesson ran at
    if by == "student":
        rows = [["שם", "כיתה", "תאריך", "רמה", "קבוצה", *[f"{t} (מתוך 2)" for t in titles], f"ציון (מתוך {out_of})",
                 "הערת מורה", "ציון אושר", "סיום"]]
        present = set()
        for f in flows:
            r = rubric(f)
            vals = [x["confirmed"] if x["confirmed"] is not None else x["score"] for x in r["items"]]
            for m in f.members or [None]:
                present.add(m)
                rows.append([names.get(m, "") if m else "(ללא שמות)", lesson.class_name, lesson.date, lvl, f.label,
                             *["" if v is None else v for v in vals], "" if r["total"] is None else r["total"], r["note"],
                             "כן" if r["confirmed"] else "לא", end.get(f.rec["ended"], "")])
        for sid, nm in sorted(names.items(), key=lambda x: x[1]):
            if sid not in present and (active is None or sid in active):
                rows.append([nm, lesson.class_name, lesson.date, lvl, "לא נכח/ה", *[""] * len(titles), "", "", "", ""])
        return rows
    rows = [["קבוצה", "תרגיל", "רמה", "שלב אחרון", "סיום", "רמזים", "מדידות", "ניסיונות שנדחו", "הסבר מוביל",
             *[f"{t} (מוצע)" for t in titles], *[f"{t} (מאושר)" for t in titles], f"סה״כ (מתוך {out_of})",
             "ציון אושר", "הערת מורה", "מידע חסר"]]
    for f in flows:
        r, c = rubric(f), card(f, 0)
        rows.append([f.label, f.ex.get("title", ""), lvl, c["phase_label"], end.get(f.rec["ended"], ""), c["hints_used"],
                     len(f.rec["windows"]) + len(f.rec["snapshots"]), c["early_marks"], c["hypothesis_label"] or "",
                     *["" if x["score"] is None else x["score"] for x in r["items"]],
                     *["" if x["confirmed"] is None else x["confirmed"] for x in r["items"]],
                     "" if r["total"] is None else r["total"], "כן" if r["confirmed"] else "לא", r["note"], f.rec.get("open_missing") or ""])
    return rows
