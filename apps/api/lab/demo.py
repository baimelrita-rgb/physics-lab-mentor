"""A demo class with four past lessons, so the "class" tab has something to show (round 3: from a button).

Sessions are driven through the real state machine with a simulated clock, so durations, hints,
misconceptions and suggested scores are computed exactly as in a real lesson. The last lessons are inquiry
lessons on the flow skeleton (docs/23, stage 10), driven the same way through FlowSession. All data is invented and
the class is named "(הדגמה)". Used by tools/seed_demo_class.py and POST /api/teacher/demo-class.
"""
import time

from . import content
from .roster import Roster
from .session import Session
from .teacher import Lesson
from . import ability_report

CLASS = "י׳2 (הדגמה)"
LEVEL = "G10"          # a tenth-grade class (docs/19); the reports show the level of every lesson
GROUPS = ["קבוצה א", "קבוצה ב", "קבוצה ג", "קבוצה ד", "קבוצה ה"]
# Invented names (first name + initial). Groups are reshuffled between lessons, as in class.
NAMES = ["נועה כ.", "עומר ל.", "דנה ש.", "יואב מ.", "מאיה ר.", "איתי ב.", "שירה ג.", "אדם ח.",
         "תמר פ.", "רון ז.", "ליה ע.", "גיא נ.", "אור ס.", "עדי ק.", "נדב ת."]
SHUFFLES = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
            [0, 4, 8, 1, 5, 9, 2, 6, 10, 3, 7, 11, 12, 13, 14],
            [0, 5, 10, 1, 6, 11, 2, 7, 12, 3, 8, 13, 4, 9, 14],
            [0, 6, 12, 1, 7, 13, 2, 8, 14, 3, 9, 4, 10, 5, 11]]


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def to_evidence(s, c, hyp, think=60):
    s.answer_theory(content.answer_key()[s.exercise_id]["check_answer"]); c.t += 90; s.advance()
    s.submit_prediction({"speed_rpm": "down", "f_drive_hz": "same"}); c.t += 60; s.advance()
    c.t += 30; s.advance()
    c.t += think; s.choose_hypothesis(hyp); c.t += 20; s.advance()


def strong(s, c, extra=0):
    to_evidence(s, c, "H-LOAD")
    s.open_channel("f_drive_hz", "same"); s.open_channel("torque_nm", "up")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"], s.add_reading("torque_nm", 20)["id"]]
    c.t += 150 + extra; s.advance()
    c.t += 120; s.submit_reason("התדר נשאר 50 והמומנט עלה, לכן ההאטה מהעומס", ids)
    c.t += 40; s.add_reading("torque_nm", 30); c.t += 60; s.advance()
    c.t += 90; s.submit_exit("כן. כשהעומס גדל ההחלקה גדלה והמהירות יורדת גם בתדר קבוע.")


def needs_hints(s, c):
    to_evidence(s, c, "H-LOAD", think=150)
    c.t += 200; s.request_hint()
    c.t += 160; s.request_hint()
    s.open_channel("torque_nm")                      # opened only after two hints
    s.open_channel("f_drive_hz")
    ids = [s.add_reading("f_drive_hz", 5)["id"], s.add_reading("f_drive_hz", 20)["id"], s.add_reading("torque_nm", 20)["id"]]
    c.t += 120; s.advance()
    c.t += 150; s.submit_reason("המומנט עלה והתדר לא השתנה", ids)
    c.t += 60; s.add_reading("torque_nm", 32); c.t += 30; s.advance()
    c.t += 120; s.submit_exit("כן, בגלל ההחלקה")


def freq_misconception(s, c):
    to_evidence(s, c, "H-FREQ")
    ids = [s.add_reading("speed_rpm", 5)["id"], s.add_reading("speed_rpm", 20)["id"]]
    c.t += 120; s.advance()
    c.t += 100; s.submit_reason("המהירות ירדה כי התדר ירד", ids)
    c.t += 380; s.request_hint()                     # stuck in evidence after the redirect
    s.open_channel("f_drive_hz", "down")
    c.t += 200


def stuck_evidence(s, c):
    to_evidence(s, c, "H-LOAD", think=240)
    c.t += 420; s.request_hint()
    s.open_channel("torque_nm"); c.t += 180


PLANS = [  # one entry per lesson: (days ago, profile per group). Later lessons improve.
    (27, [strong, freq_misconception, freq_misconception, stuck_evidence, needs_hints]),
    (20, [strong, freq_misconception, needs_hints, stuck_evidence, needs_hints]),
    (13, [strong, needs_hints, freq_misconception, needs_hints, strong]),
    (6, [strong, strong, needs_hints, needs_hints, strong]),
]



# ---------- inquiry lessons (EXP-1, a simulation): the same groups, now on the skeleton ----------
INQ_EXERCISE = "EXP-1"
SIGNALS = {"signals": ["output_frequency", "line_current", "load_command", "shaft_speed"], "reason": "נשווה תדר ועומס"}
HYPS = {"items": [{"text": "העומס עלה", "expect": "דרגת העומס ביומן השתנתה"},
                  {"text": "התדר ירד", "expect": "התדר בפועל ירד"}], "leading": 0}
PLAN = {"action": "set_control:load", "value": "L1", "hold": ["output_frequency"],
        "prediction": {"role": "line_current", "expect": "baseline", "half_width": 0.05}, "change_mind": "אם הזרם יישאר גבוה"}
CONCLUSION = {"text": "בתדר 35 הרץ הזרם עלה מ־0.73 אמפר ל־0.94 אמפר כשדרגת העומס עלתה, והחזרת העומס החזירה אותו ל־0.73 אמפר",
              "rows": ["baseline", "change", "verify"]}
TRANSFER = {"text": "נשנה רק דבר אחד בכל פעם, נשאיר את השאר קבוע ונשווה חלונות יציבים לבסיס"}


def _window(f, c, wait):
    c.t += wait
    f.act("capture", {"t0": f.engine.now() - 5, "t1": f.engine.now()})


def _to_hypothesize(f, c):
    f.act("task", SIGNALS)
    c.t += 15
    f.act("capture", {"t0": 9, "t1": 14})
    f.act("predict", {"text": "אם העומס יעלה הזרם יעלה"})
    c.t += 18
    f.act("capture", {"t0": 28, "t1": 33})


def _test_and_conclude(f, c, think=60):
    f.act("plan", PLAN)
    c.t += think
    f.act("confirm", {})
    _window(f, c, 12)
    c.t += 120
    f.act("conclude", CONCLUSION)
    c.t += 60
    f.act("transfer", TRANSFER)


def inq_strong(f, c):
    _to_hypothesize(f, c)
    c.t += 90
    f.act("hypotheses", HYPS)
    _test_and_conclude(f, c)


def inq_hints(f, c):
    _to_hypothesize(f, c)
    c.t += 200; f.act("hint", {})
    c.t += 150; f.act("hint", {})
    f.act("hypotheses", HYPS)
    _test_and_conclude(f, c, think=150)


def inq_command(f, c):
    """Leads with "the frequency command changed" (a misconception), gets stuck and ends with what is missing."""
    _to_hypothesize(f, c)
    c.t += 120
    f.act("hypotheses", {"items": [{"text": "ביקשו מהווסת תדר אחר", "expect": "פקודת התדר תשתנה"},
                                   {"text": "העומס עלה", "expect": "הזרם יעלה"}], "leading": 0})
    c.t += 380; f.act("hint", {})
    c.t += 120
    f.act("end_open", {"missing": "לא ידענו איפה רואים את פקודת התדר כדי לבדוק אותה"})


INQ_PLANS = [  # (days ago, profile per group)
    (4, [inq_strong, inq_command, inq_hints, inq_command, inq_hints]),
    (1, [inq_strong, inq_strong, inq_hints, inq_command, inq_strong]),
]


def build_inquiry(owner: str, recordings: dict, ids: list[str], flows: list | None = None) -> list[tuple[Lesson, list]]:
    """The inquiry lessons of the demo class (closed, not saved). `flows` are the groups that came before, so a
    student's first time at an ability shows as new in the personal summary."""
    from .flow import FlowSession
    now = time.time()
    seen = list(flows or [])
    out = []
    for n, (days_ago, profiles) in enumerate(INQ_PLANS):
        order = [ids[i] for i in SHUFFLES[n % len(SHUFFLES)]]
        start = now - days_ago * 86400
        lesson = Lesson(INQ_EXERCISE, clock=lambda: start, owner=owner, class_name=CLASS,
                        date=time.strftime("%Y-%m-%d", time.localtime(start)), stations=len(GROUPS))
        lesson.clock = time.time
        lesson.closed = True
        lesson.level = LEVEL
        groups = []
        for g, (group, run) in enumerate(zip(GROUPS, profiles)):
            c = Clock(start)
            f = FlowSession(INQ_EXERCISE, label=group, lesson_id=lesson.id, clock=c, recordings=recordings)
            f.members = order[g * 3:(g + 1) * 3]
            f.rec["prior"] = ability_report.prior_best(seen, f.members, f.created)
            run(f, c)
            lesson.session_ids.append(f.id)
            groups.append(f)
        seen += groups
        out.append((lesson, groups))
    return out


def build(owner: str, rec, roster: Roster, recordings: dict | None = None) -> list[tuple[Lesson, list]]:
    """Creates the roster and returns the closed lessons with their sessions (not saved). With `recordings`,
    the inquiry lessons follow (their groups are FlowSessions)."""
    roster.remove_class(owner, CLASS)
    now = time.time()
    ids = [s["id"] for s in roster.add(owner, CLASS, NAMES)]
    out = []
    for n, (days_ago, profiles) in enumerate(PLANS):
        order = [ids[i] for i in SHUFFLES[n]]
        start = now - days_ago * 86400
        lesson = Lesson("EX-01", clock=lambda: start, owner=owner, class_name=CLASS,
                        date=time.strftime("%Y-%m-%d", time.localtime(start)), stations=len(GROUPS))
        lesson.clock = time.time
        lesson.closed = True
        lesson.level = LEVEL
        sessions = []
        for g, (group, run) in enumerate(zip(GROUPS, profiles)):
            c = Clock(start)
            s = Session("EX-01", rec, clock=c, label=group, lesson_id=lesson.id)
            s.members = order[g * 3:(g + 1) * 3]
            run(s, c)
            s.clock = time.time
            lesson.session_ids.append(s.id)
            sessions.append(s)
        out.append((lesson, sessions))
    if recordings is not None:
        out += build_inquiry(owner, recordings, ids)
    return out
