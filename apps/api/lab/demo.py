"""A demo class with four past lessons, so the "class" tab has something to show (round 3: from a button).

Sessions are driven through the real state machine with a simulated clock, so durations, hints,
misconceptions and suggested scores are computed exactly as in a real lesson. All data is invented and
the class is named "(הדגמה)". Used by tools/seed_demo_class.py and POST /api/teacher/demo-class.
"""
import time

from . import content
from .roster import Roster
from .session import Session
from .teacher import Lesson

CLASS = "י׳2 (הדגמה)"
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



def build(owner: str, rec, roster: Roster) -> list[tuple[Lesson, list[Session]]]:
    """Creates the roster and returns the closed lessons with their sessions (not saved)."""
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
    return out
