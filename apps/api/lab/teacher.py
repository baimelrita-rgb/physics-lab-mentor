"""Teacher side: lessons, live cards, alerts and the suggested rubric (UI doc · live lesson).

This module may read the answer key: the teacher is allowed to see it.
"""
from __future__ import annotations

import os
import random
import time
import uuid
from dataclasses import dataclass, field

from . import content, envelope
from .session import HINT_STATES, HINT_QUOTA, PHASES, STEP_OF, STEPS, Session

# A station is "stuck" after this long in one investigation step (UI doc: max_dwell).
STUCK_SECONDS = float(os.environ.get("STUCK_SECONDS", "300"))
INVESTIGATION = {"HYPOTHESIZE", "EVIDENCE", "REASON"}
# Plan L8: how long a group may stay in a step before it counts as stuck. Background and prediction have their
# own, shorter limits; an exercise can set its own in `meta: {stuck: {THEORY: 300}}` (seconds, per state).
EARLY_STUCK = {"THEORY": 240, "PREDICT": 180}


def stuck_limit(s: Session) -> float | None:
    own = ((s.ex.get("meta") or {}).get("stuck") or {}).get(s.state)
    if own:
        return float(own)
    if s.state in INVESTIGATION:
        return STUCK_SECONDS
    if s.state in EARLY_STUCK:
        return min(EARLY_STUCK[s.state], STUCK_SECONDS)      # a shorter STUCK_SECONDS (demos) shortens these too
    return None
RUBRIC = ["השערה ותחזית", "בחירת בדיקה", "איכות ראיה", "מסקנה ובדיקה חוזרת"]
from . import brains as _brains
# Brain 1 is the single source of misconceptions (content/brains/knowledge.yaml).
MISCONCEPTIONS = {m: v["short"] for m, v in _brains.knowledge()["misconceptions"].items()}
STATE_LABEL = {"THEORY": "רקע", "PREDICT": "תחזית", "OBSERVE": "צפייה", "HYPOTHESIZE": "השערה",
               "EVIDENCE": "ראיות", "REASON": "נימוק", "RECHECK": "בדיקה חוזרת", "EXIT": "שאלת יציאה",
               "CLOSED": "הושלם"}


@dataclass
class Lesson:
    exercise_id: str
    clock: callable = time.time
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    code: str = field(default_factory=lambda: f"{random.randint(0, 999999):06d}")
    started: float = 0.0
    session_ids: list[str] = field(default_factory=list)
    closed: bool = False
    owner: str = ""             # teacher username; "" = demo mode
    # Lesson prep (UI doc: teacher screens, lesson prep wizard).
    class_name: str = ""
    date: str = ""
    stations: int = 1
    hint_quota: int = HINT_QUOTA
    allow_ask: bool = True
    deduction: str = "none"     # "none" | "per_hint": one point off the total per hint the student asked for
    planned: bool = False       # saved for later; stations cannot join until the teacher opens it
    closed_at: float = 0.0      # when the lesson ended (by the teacher or automatically)
    tenant_id: str = "default"  # school / network (MVP package 4); the teacher's tenant
    pace_limit: int = -1        # hold the class at this step for a discussion (-1 = free pace)
    safety_briefing: bool = True  # groups confirm the station's safety briefing before step 1 (U7)
    simple_view: bool = False     # simple display for every group (plan U3)
    level: str = ""               # docs/19: syllabus level (content/brains/syllabus.yaml); "" = the default level
    station_check: bool = False   # groups compare the station's displays with the expected values first
    run_speed: float = 1.0        # inquiry exercises (docs/23, stage 8): how fast the simulated run goes (1 = real time)
    scaffolds: dict = field(default_factory=dict)   # inquiry exercises: the teacher's scaffold override for every group
    modules: dict = field(default_factory=dict)     # docs/21 section 15: what the lesson turns on (content/modules.yaml)
    extended_s: float = 0.0       # extra time the teacher gave before the automatic close
    handoff_note: str = ""        # a note for the regular teacher, written by a substitute (plan U9)
    handoff_by: str = ""
    warned_at: float = 0.0
    share: str = "note"           # round 3: what students see after the grade is confirmed: note | grade | none        # "5 minutes left" was sent to the tablets (round 2, 4.3)
    snapshots: list = field(default_factory=list)   # reasoning picked for class discussion (shown without names)

    def __post_init__(self):
        self.started = self.clock()


def evidence_channels(s: Session) -> set[str]:
    key = s.key
    return {c for item in key["evidence"] for c in item["any_of"]}


def _cited_channel(s: Session, channel: str) -> bool:
    cited = {c for a in s.attempts for c in a.get("cited", [])}
    return any(r["channel"] == channel and r["id"] in cited for r in s.readings) or channel in s.open_channels


def _theory_suggest(s: Session) -> str:
    """Round 3 (docs/18): point to the card the comprehension question is about, not always the first one."""
    ex = s.ex
    cards = ex.get("cards") or []
    want = (ex.get("check") or {}).get("highlight_card")
    n = cards.index(want) + 1 if want in cards else 1
    from . import content
    kc = content.exercises().get("knowledge_cards", {})
    title = (kc.get(cards[n - 1]) or {}).get("title", "") if cards else ""
    return f"כדאי לעבור איתם על כרטיס {n}" + (f" (״{title}״)" if title else "") + " לפני שהם מתקדמים עם ההשערה."


def _station_suggest(s: Session, kind: str) -> str:
    """What the teacher's safety alert suggests, from the station brain (brain 2)."""
    sug = ((_brains.station(_brains.station_type_of(s.ex)).get("safety") or {}).get("teacher_suggest") or {})
    return sug.get(kind) or "גשו לעמדה ובדקו שהיא בטוחה לפני שממשיכים."


def _role_cited(s: Session, role: str) -> bool:
    return any(_cited_channel(s, ch) for ch in _brains.role_channels(_brains.station_type_of(s.ex), role))


def _role_open(s: Session, role: str) -> bool:
    return any(ch in s.open_channels for ch in _brains.role_channels(_brains.station_type_of(s.ex), role))


def _rule_holds(s: Session, rule: dict) -> bool:
    """A misconception rule from brain 1 (detect_if / ignore_if). Every key must hold."""
    checks = {
        "hypothesis": lambda v: s.hypothesis == v,
        "hypothesis_not": lambda v: s.hypothesis != v,
        "role_cited": lambda v: _role_cited(s, v),
        "role_not_open": lambda v: not _role_open(s, v),
    }
    return bool(rule) and all(checks[k](v) for k, v in rule.items())


def misconceptions_of(s: Session) -> list[str]:
    """Misconceptions for the teacher. The rules that refine them live in brain 1 (detect_if, ignore_if),
    in roles, so no hypothesis, misconception or channel is named here (docs/23, stage 1)."""
    rules = _brains.knowledge()["misconceptions"]
    out = [a["misconception"] for a in s.attempts if a.get("misconception")]
    # Misconceptions the classifier found in the student's own words (teacher information only).
    for item in [a.get("classification") for a in s.attempts] + [q.get("classification") for q in s.asks]:
        m = (item or {}).get("misconception")
        if m and m != "none" and (item or {}).get("intent") != "unclear" and m not in out:
            # Improvement plan L2: the group's own work outweighs a word match.
            if _rule_holds(s, (rules.get(m) or {}).get("ignore_if") or {}):
                continue
            out.append(m)
    # Detected from the work itself (brain 1: detect_if).
    for m, v in rules.items():
        if m not in out and _rule_holds(s, v.get("detect_if") or {}):
            out.append(m)
    return out


def _rubric_detail(s: Session) -> list[dict]:
    from .grading import rubric_detail
    return rubric_detail(s)


def rubric(s: Session) -> list[int | None]:
    """Suggested score per aspect (rubric v2, lab/grading.py). The teacher confirms."""
    from .grading import rubric as _r
    return _r(s)


CHANNEL_NAME = lambda k: content.channel_index()[k]["name"]  # noqa: E731


def safety_events(s: Session) -> list[dict]:
    """Envelope events the station has reached so far (in a recording: up to the second shown)."""
    upto = s.visible_t()
    return [e for e in envelope.for_recording(s.recording) if e["t"] <= upto]


def alerts(s: Session) -> list[dict]:
    out = []
    for e in safety_events(s):
        unit = content.channel_index()[e["channel"]]["unit"]
        where = "בהקלטה" if s.recording.data_origin == "synthetic" else "בעמדה"
        verb = "מעל" if e["limit"] is not None and e["value"] >= e["limit"] else "מתחת ל־"
        out.append({"kind": "safety" if e["level"] == "stop" else "safety_warn",
                    "title": f"בטיחות: {e['title']}" + ("" if e["level"] == "stop" else " · התקרבות לסף"),
                    "text": f"{s.label}: {CHANNEL_NAME(e['channel'])} {e['value']:g} {unit} {verb} {e['limit']:g} {unit}"
                            f" ({where}, שנייה {e['t']})." + ("" if e.get("status") == "approved" else " ערך הסף עוד לא אושר סופית."),
                    "suggest": _station_suggest(s, "limit")})
    if s.hold:
        said = f"כתבו: ״{s.hold['text']}״" if s.hold["text"] else "לחצו על ״בעיה בעמדה״"
        out.append({"kind": "hazard", "title": "סכנה בעמדה",
                    "text": f"{s.label} {said}. העבודה בעמדה נעצרה.",
                    "suggest": _station_suggest(s, "hazard")})
    if s.concern:
        if s.concern["kind"] == "distress":
            out.append({"kind": "distress", "title": "פנייה רגישה",
                        "text": f"{s.label} כתבו: ״{s.concern['text']}״",
                        "suggest": "גשו לקבוצה עכשיו, בשקט ובנפרד מהכיתה. במידת הצורך פנו ליועצת. סמנו ״טיפלתי״ כשסיימתם."})
        elif s.concern["kind"] == "struggling":
            out.append({"kind": "struggling", "title": "מתקשים ומבקשים עזרה",
                        "text": f"{s.label} כתבו: ״{s.concern['text']}״ (בשלב {step_name(s)})",
                        "suggest": "גשו לקבוצה ושאלו מה כבר ברור להם. סמנו ״טיפלתי״ כשסיימתם."})
        else:
            out.append({"kind": "offensive", "title": "שפה פוגענית",
                        "text": f"{s.label} כתבו: ״{s.concern['text']}״",
                        "suggest": "שיחה קצרה עם הקבוצה. סמנו ״טיפלתי״ כשסיימתם."})
    bad = [i for i in s.check_items() if s.station_check.get(i["key"]) == "bad"] if s.state == "THEORY" else []
    if bad:
        out.append({"kind": "station_check", "title": "בדיקת עמדה: ערך לא תואם",
                    "text": f"{s.label}: " + ", ".join(f"{i['what']} (צפוי {i['expect']})" for i in bad) + ".",
                    "suggest": "גשו לעמדה ובדקו את ההגדרה לפי דף ההכנה. אחרי התיקון הקבוצה מסמנת ״תואם״."})
    if s.moved_at and s.clock() - s.moved_at < 180:
        out.append({"kind": "moved", "title": "עברו לטאבלט אחר",
                    "text": f"{s.label} המשיכו את העבודה בטאבלט אחר {ago(int(s.clock() - s.moved_at))}. הטאבלט הקודם נעצר.",
                    "suggest": "אם זו טעות, אפשר להעביר בחזרה מהיומן של הקבוצה."})
    if s.hand_at:
        secs = int(s.clock() - s.hand_at)
        out.append({"kind": "hand", "title": "מבקשים את המורה",
                    "text": f"{s.label} ביקשו את המורה {ago(secs)}, בשלב {step_name(s)}."
                            + (f" הסיבה: {s.hand_reason}." if s.hand_reason else ""),
                    "suggest": "גשו לעמדה, וסמנו ״טיפלתי״ כשסיימתם."})
    limit = stuck_limit(s)
    if limit and s.time_in_state() > limit and not s.paused and not s.hold:
        secs = int(s.time_in_state())
        extra = "" if len(s.open_channels) > len(s.ex["initial_channels"]) else ", בלי ערוץ פתוח נוסף"
        out.append({"kind": "stuck", "title": "תקוע",
                    "text": f"{s.label}: {duration(secs)} בשלב {step_name(s)}{extra if s.state in INVESTIGATION else ''}.",
                    "suggest": "גשו לבדוק את ההכנה בעמדה." if s.phase() == 0 else STUCK_ASK.get(s.state, STUCK_ASK["EVIDENCE"])})
    rejected = [a for a in s.attempts if not a.get("passed")]
    if len(rejected) >= 3 and s.state in INVESTIGATION and not any(a.get("passed") for a in s.attempts):
        missing = (rejected[-1].get("detail") or {}).get("missing_evidence", [])
        out.append({"kind": "loop", "title": "חוזרים על נימוק",
                    "text": f"{s.label}: {len(rejected)} נימוקים לא התקבלו" + (f". חסר: {', '.join(missing)}." if missing else "."),
                    "suggest": "גשו לקבוצה ושאלו מה ההשערה שלהם ואיזו קריאה תבדוק אותה."})
    if s.hint_quota and s.hint_sources.count("student") >= s.hint_quota:
        out.append({"kind": "hint3", "title": "השתמשו בכל הרמזים", "text": f"{s.label}: נוצלו כל {s.hint_quota} הרמזים של הקבוצה.",
                    "suggest": "בדקו בעל פה אם הקבוצה יודעת מה היא מחפשת בגרף."})
    if any(e["type"] == "student.theory_missed" for e in s.events):
        out.append({"kind": "theory_missed", "title": "שאלת ההבנה לא נענתה נכון",
                    "text": f"{s.label} עברו את שאלת ההבנה אחרי שתי טעויות.",
                    "suggest": _theory_suggest(s)})
    now = s.clock()
    confused = [e for e in s.events if e["type"] == "student.asked" and e.get("intent") == "confusion" and now - e["at"] <= 300]
    if len(confused) >= 3 and s.state in INVESTIGATION and not s.paused:       # plan L3: three in five minutes = stuck
        out.append({"kind": "stuck", "title": "תקועים: לא מבינים",
                    "text": f"{s.label} כתבו {len(confused)} פעמים בחמש דקות שהם לא מבינים מה לעשות.",
                    "suggest": "גשו לקבוצה ושאלו: מה ההשערה שלכם, ואיזו קריאה תבדוק אותה?"})
    off = [q for q in s.asks[s.offtopic_seen:] if q["intent"] == "off_topic"]
    if off:
        out.append({"kind": "offtopic", "title": "מחוץ לתחום",
                    "text": f"{s.label}: שאלה שאינה קשורה לתרגיל. המנטור החזיר את הקבוצה לתרגיל.",
                    "suggest": "בדקו אם הקבוצה תקועה ומחפשת דרך לצאת מהמשימה."})
    for m in misconceptions_of(s)[-1:]:
        out.append({"kind": "misconception", "title": "תפיסה שגויה",
                    "text": f"{s.label}: {MISCONCEPTIONS[m]}.",
                    "suggest": s.redirects.get(m, "")})
    return out


URGENCY = {"hazard": -4, "distress": -3, "struggling": -1, "safety": -2, "station_check": -1, "hand": -1, "stuck": 0, "loop": 0, "hint3": 1, "approve": -1, "problem": 0}


def deduction(s: Session, policy: str) -> int:
    from .grading import deduction as _d
    return _d(s, policy)


OUTCOME_LABEL = {"supported": "נתמך בראיות", "insufficient_valid": "נתמך (אין די ראיות)", "unsupported": "חסרה ראיה",
                 "misconception": "תפיסה שגויה", "not_matching": "הראיות לא מתאימות להשערה",
                 "insufficient_unjustified": "לא הוסבר מה חסר", "weak_reason": "הקריאות טובות, הניסוח חלש"}


def step_name(s: Session) -> str:
    """The step as the teacher sees it: "הכנה" while safety or the station check is still to be done."""
    return PHASES[0] if s.phase() == 0 else STATE_LABEL[s.state]


def ago(secs: int) -> str:
    """Round 2, 5.6: "לפני 40 שניות", "לפני דקה", "לפני 3 דקות" (not "לפני 0:11 דקות")."""
    if secs < 60:
        return f"לפני {secs} שניות" if secs != 1 else "לפני שנייה"
    m = secs // 60
    return "לפני דקה" if m == 1 else "לפני שתי דקות" if m == 2 else f"לפני {m} דקות"


def duration(secs: int) -> str:
    m = secs // 60
    return f"{secs} שניות" if m == 0 else "דקה" if m == 1 else "שתי דקות" if m == 2 else f"{m} דקות"


# Round 2, 4.4: what to ask a group that is stuck, by step. A question about "your two hypotheses"
# means nothing before the group has chosen one.
STUCK_ASK = {
    "THEORY": "שאלו: איזה משפט בכרטיס לא ברור לכם?",
    "PREDICT": "שאלו: מה לדעתכם יקרה למהירות כשמשהו משתנה בעמדה?",
    "OBSERVE": "שאלו: מה אתם רואים שמשתנה בגרף?",
    "HYPOTHESIZE": "שאלו: איזו מההשערות מתאימה למה שראיתם, ולמה?",
    "EVIDENCE": "שאלו: איזו מדידה תבדיל בין ההשערה שלכם להשערה אחרת?",
    "REASON": "שאלו: על אילו שתי קריאות הנימוק שלכם נשען?",
    "RECHECK": "שאלו: מה קורה בהמשך ההקלטה, והאם זה מתאים למסקנה?",
    "EXIT": "שאלו: מה למדתם היום על מה שקרה בעמדה?",
}


def card(s: Session, index: int, policy: str = "none") -> dict:
    al = alerts(s)
    urgency = min([URGENCY.get(a["kind"], 2) for a in al], default=3)
    hyp = content.exercises()["hypotheses"].get(s.hypothesis) if s.hypothesis else None
    flag = {-4: "סכנה בעמדה", -3: "פנייה רגישה", -2: "בטיחות", -1: "יד מורמת", 0: "תקוע", 1: "רמז 3"}.get(urgency) or ("הושלם" if s.state == "CLOSED" else None)
    from .grading import rubric_detail, total
    detail = rubric_detail(s)
    scores = s.teacher_scores or [d["score"] for d in detail]
    tot = total(scores, s, policy)
    return {
        "id": s.id, "label": s.label, "members": s.members, "index": index,
        "questions": {"definition": sum(1 for q in s.asks if q["intent"] == "definition"),
                      "confusion": sum(1 for q in s.asks if q["intent"] == "confusion")}, "state": s.state, "stage": step_name(s),
        "step": STEP_OF[s.state], "phase": s.phase(), "phase_label": PHASES[s.phase()], "seconds_in_state": int(s.time_in_state()), "paused": s.paused,
        "hypothesis": s.hypothesis, "hypothesis_label": hyp, "hints_used": s.hints_used, "quota": s.hint_quota,
        "flag": flag, "urgency": urgency, "simple": s.simple,
        "hints_total": len(s.ex["hints"]), "can_hint": s.state in HINT_STATES,
        "next_hint": s.ex["hints"][s.hints_used] if s.state in HINT_STATES and s.hints_used < len(s.ex["hints"]) else None, "hand_since": int(s.clock() - s.hand_at) if s.hand_at else None, "alerts": al, "rubric": scores, "confirmed": s.teacher_scores is not None, "locked": s.scores_locked, "finished": s.state == "CLOSED",
        "deduction": tot["deduction"], "total": tot["total"], "total_formula": tot["formula"],
        "rubric_why": [d["why"] for d in detail],
    }


def live(lesson: Lesson, sessions: dict[str, Session]) -> dict:
    ss = [sessions[i] for i in lesson.session_ids if i in sessions]
    cards = [card(s, i + 1, lesson.deduction) for i, s in enumerate(ss)]
    # Cards keep their place (group number), so a button never moves under the teacher's finger
    # (improvement plan A2, two teachers' hints reached the wrong group). Urgency goes to a separate
    # strip: `attention`, most urgent first.
    attention = [c["id"] for c in sorted(cards, key=lambda c: (c["urgency"], c["index"])) if c["urgency"] <= 1]
    counts: dict[str, set] = {}
    for s in ss:
        for m in misconceptions_of(s):
            counts.setdefault(m, set()).add(s.id)
    ex = content.exercises()["exercises"].get(lesson.exercise_id)
    if ex is None:                                  # an inquiry exercise (flow skeleton, docs/21): its own fields
        from .flow import exercise as flow_exercise
        fx = flow_exercise(lesson.exercise_id)
        ex = {"title": fx["title"], "subtitle": fx.get("subtitle", ""), "status": fx.get("status", "draft"), "stop_s": 0, "kind": "inquiry"}
    return {
        "pace_limit": lesson.pace_limit, "snapshots": lesson.snapshots, "rubric_help": RUBRIC_HELP,
        "working": sum(1 for x in (sessions.get(i) for i in lesson.session_ids) if x and x.state != "CLOSED"),
        "lesson": {"id": lesson.id, "note": lesson.handoff_note, "code": lesson.code, "exercise_id": lesson.exercise_id,
                   "title": ex["title"], "subtitle": ex["subtitle"], "status": ex["status"],
                   "stop_s": ex["stop_s"], "elapsed": int((lesson.closed_at or lesson.clock()) - lesson.started),
                   "warned": bool(lesson.warned_at), "note_by": lesson.handoff_by, "share": lesson.share,
                   "closed": lesson.closed, "kind": ex.get("kind", "classic")},
        "cards": cards,
        "attention": attention,
        "alerts": sorted((dict(a, station=c["label"], session=c["id"]) for c in cards for a in c["alerts"]),
                         key=lambda a: URGENCY.get(a["kind"], 2)),
        "rubric_aspects": RUBRIC,
        "misconceptions": sorted(({"id": m, "label": MISCONCEPTIONS[m], "count": len(v)} for m, v in counts.items()),
                                 key=lambda x: -x["count"]),
        "steps": STEPS,
    }


def detail(s: Session) -> dict:
    """Everything about one station, including the answer key (teacher only)."""
    key = s.key
    hyp = content.exercises()["hypotheses"]
    t0 = s.events[0]["at"] if s.events else 0
    names = {k: v["name"] for k, v in content.channel_index().items()}
    pred = None
    if s.prediction:
        pred = {"directions": {names.get(k, k): v for k, v in s.prediction["directions"].items()},
                "text": s.prediction["text"]}

    def event(e: dict) -> dict:
        # Round 2, 4.5: one clock. "at_s" is the lesson time; a reading's own second stays "t" (the recording's).
        out = {**{k: v for k, v in e.items() if k != "at"}, "at_s": int(e["at"] - t0)}
        if e.get("code") in hyp:
            out["code_label"] = hyp[e["code"]]
        if e.get("outcome"):
            out["outcome_label"] = OUTCOME_LABEL.get(e["outcome"], e["outcome"])
        if "to" in out:
            out["to"] = STATE_LABEL.get(out["to"], out["to"])
        if "channel" in out:
            out["channel"] = names.get(out["channel"], out["channel"])
        return out
    return {
        "id": s.id, "label": s.label, "state": s.state, "stage": step_name(s),
        "expected": {"cause": key["cause"], "cause_label": hyp[key["cause"]], "conclusion": key["conclusion"]},
        "prediction": pred, "theory_answer": s.theory_answer,
        "hypothesis_label": hyp.get(s.hypothesis) if s.hypothesis else None,
        "readings": s.readings, "attempts": [{k: v for k, v in a.items() if k != "detail"}
                                              | {"missing": a["detail"]["missing_evidence"],
                                                 "outcome_label": OUTCOME_LABEL.get(a.get("outcome"), a.get("outcome")),
                                                 "misconception_label": MISCONCEPTIONS.get(a.get("misconception")) if a.get("misconception") else None,
                                                 "hypothesis_label": hyp.get(a.get("hypothesis")) if a.get("hypothesis") else None}
                                              for a in s.attempts],
        "exit_answer": s.exit_answer, "exit_check": s.exit_check, "rubric": rubric(s), "rubric_aspects": RUBRIC,
        "rubric_why": [d["why"] for d in _rubric_detail(s)],
        "confirmed_scores": s.teacher_scores, "teacher_note": s.teacher_note,
        "locked": s.scores_locked, "finished": s.state == "CLOSED", "extension": s.extension_answer,
        "simple": s.simple,
        "asks": s.asks, "hints": [{"level": i + 1, "text": t, "by": s.hint_sources[i]} for i, t in enumerate(s.hint_texts)],
        "timeline": [event(e) for e in s.events],
    }


def confirm_suggested(s: Session) -> dict | None:
    """Confirm the suggestion when it is complete and clean. Returns a review item when the teacher
    should look herself, None when confirmed or already confirmed."""
    if s.teacher_scores is not None:
        return None
    sug = rubric(s)
    if None in sug:
        return {"id": s.id, "label": s.label, "reason": "עוד לא ניתן לשפוט את כל ההיבטים"}
    if misconceptions_of(s):
        return {"id": s.id, "label": s.label, "reason": "זוהתה תפיסה שגויה: כדאי לקרוא את הנימוק"}
    confirm_scores(s, sug, s.teacher_note)
    return None


def attention(s: Session) -> tuple[int, int]:
    """(needs the teacher now, safety) for the header badge."""
    kinds = {a["kind"] for a in alerts(s)}
    return (int(bool(kinds & {"hand", "stuck", "safety", "distress", "hazard"})),
            int(bool(kinds & {"safety", "distress", "hazard"})))


RUBRIC_HELP = {
    "השערה ותחזית": "2: תחזית נכונה והשערה סופית נכונה, בלי רמז לפניה · 1: רק אחת מהן, או שתיהן אחרי רמז · 0: אף אחת",
    "בחירת בדיקה": "2: פתחו ערוץ שמכריע בין ההשערות לפני כל רמז · 1: פתחו אותו אחרי רמז · 0: לא פתחו",
    "איכות ראיה": "2: הקריאות מכסות את כל פריטי הראיה · 1: חלק מהם · 0: אף אחד, או קריאה פגומה שנלקחה כתקינה",
    "מסקנה ובדיקה חוזרת": "2: נימוק נתמך שמתאר את מה שנמדד ובדיקה חוזרת · 1: נתמך אבל חסר אחד מהשניים · 0: לא נתמך",
}


class ScoreError(ValueError):
    """A grade the teacher may not save as sent (plan U8)."""


def confirm_scores(s: Session, scores: list, note: str = ""):
    if len(scores) != len(RUBRIC) or any(x not in (0, 1, 2) for x in scores):
        raise ValueError("four scores, each 0, 1 or 2")
    if s.scores_locked:
        raise ScoreError("grade is locked")
    note = note.strip()[:300]
    sug = rubric(s)
    changed = [i for i, (a, b) in enumerate(zip(scores, sug)) if a != b]      # an aspect not judged yet counts as a change
    if changed and not note:       # a grade that differs from the suggestion carries the teacher's reason
        raise ScoreError("write a note for a changed score")
    s.teacher_scores = list(scores)
    s.teacher_note = note
    s._log("teacher.scored", scores=s.teacher_scores, suggested=sug, changed=[RUBRIC[i] for i in changed], note=note)


def set_note(s: Session, note: str):
    """Round 3 (docs/18): a note to the group without confirming or changing the grade."""
    if s.scores_locked:
        raise ScoreError("grade is locked")
    s.teacher_note = note.strip()[:300]
    s._log("teacher.noted", note=s.teacher_note)


def set_lock(s: Session, locked: bool):
    """Lock a grade so it is not changed by mistake. Round 2, 3.4: an aspect that was not judged yet
    is not turned into 0 behind the teacher's back: she confirms the grade first, then locks."""
    if locked and s.teacher_scores is None:
        sug = rubric(s)
        if None in sug:
            raise ScoreError("confirm first")
        confirm_scores(s, sug, s.teacher_note or "")
    s.scores_locked = locked
    s._log("teacher.grade_locked" if locked else "teacher.grade_unlocked")


def _final(s: Session, lesson: Lesson):
    from .grading import total
    sug = rubric(s)
    final = s.teacher_scores or sug
    return sug, total(final, s, lesson.deduction)


def export_csv(lesson: Lesson, sessions: dict[str, Session], by: str = "group", names: dict[str, str] | None = None,
               active: set[str] | None = None) -> str:
    """Lesson grades as CSV (UTF-8 with BOM so Excel shows Hebrew). by="group": a row per group with the
    detail. by="student": a row per student, ready for a grade book: name, class, date, grade out of 8,
    note, confirmed (plan U8). The scale is in the header; no technical columns."""
    import csv
    import io
    from .security import csv_safe
    hyp = content.exercises()["hypotheses"]
    buf = io.StringIO()
    w = csv.writer(buf)
    ex = content.exercises()["exercises"].get(lesson.exercise_id, {})
    lvl = _brains.level_tag(lesson.level)["level_label"]          # docs/20, B1: the level the lesson ran at
    def exit_cols(s: Session) -> list:
        c = s.exit_check or {}
        mark = "" if not s.exit_answer else "רעיון שגוי: " + ", ".join(c["wrong"]) if c.get("wrong") \
            else ("בלי מושג מהתרגיל" if c and not c.get("ok") else "תקינה")
        ext = s.extension_answer or {}
        return [s.exit_answer or "", mark, "" if not ext else ("נכון" if ext.get("correct") else "לא נכון")]

    if by == "student":
        # Round 2, 6.1: everything a grade book or a parent meeting needs, and a row for each absent student.
        w.writerow(["שם", "כיתה", "תאריך", "רמה", "קבוצה", *[f"{a} (מתוך 2)" for a in RUBRIC], "ניכוי רמזים", "חישוב",
                    "ציון (מתוך 8)", "הערת מורה", "ציון אושר", "סיימו את התרגיל",
                    "שאלת יציאה", "סימון שאלת יציאה", "שאלת הרחבה"])
        present = set()
        for sid in lesson.session_ids:
            s = sessions.get(sid)
            if not s:
                continue
            sug, t = _final(s, lesson)
            final = s.teacher_scores or sug
            for m in s.members or [None]:
                present.add(m)
                nm = (names or {}).get(m, "") if m else "(ללא שמות)"
                w.writerow([csv_safe(x) for x in [nm, lesson.class_name, lesson.date, lvl, s.label,
                            *["" if x is None else x for x in final], t["deduction"], t["formula"], t["total"],
                            s.teacher_note, "כן" if s.teacher_scores else "לא", "כן" if s.state == "CLOSED" else "לא",
                            *exit_cols(s)]])
        for sid_, nm in sorted((names or {}).items(), key=lambda x: x[1]):
            if sid_ not in present and (active is None or sid_ in active):    # a student who left the class is not "absent"
                w.writerow([csv_safe(x) for x in [nm, lesson.class_name, lesson.date, lvl, "לא נכח/ה", *[""] * len(RUBRIC),
                            "", "", "", "", "", "", "", "", ""]])
        return "\ufeff" + buf.getvalue()
    w.writerow(["קבוצה", "תרגיל", "רמה", "שלב אחרון", "השערה", "רמזים", "קריאות", "ניסיונות נימוק",
                *[f"{a} (מוצע, מתוך 2)" for a in RUBRIC], *[f"{a} (מאושר, מתוך 2)" for a in RUBRIC],
                "ניכוי רמזים", "סה״כ (מתוך 8)", "ציון אושר", "הערת מורה", "סיימו",
                "שאלת יציאה", "סימון שאלת יציאה", "שאלת הרחבה", "גרסת תוכן"])
    for sid in lesson.session_ids:
        s = sessions.get(sid)
        if not s:
            continue
        sug, t = _final(s, lesson)
        w.writerow([csv_safe(x) for x in [s.label, ex.get("title", ""), lvl, STATE_LABEL[s.state], hyp.get(s.hypothesis, "") if s.hypothesis else "",
                    s.hints_used, len(s.readings), len(s.attempts),
                    *["" if x is None else x for x in sug], *(s.teacher_scores or [""] * len(RUBRIC)),
                    t["deduction"], t["total"], "כן" if s.teacher_scores else "לא", s.teacher_note,
                    "כן" if s.state == "CLOSED" else "לא", *exit_cols(s), s.content_version]])
    return "\ufeff" + buf.getvalue()
