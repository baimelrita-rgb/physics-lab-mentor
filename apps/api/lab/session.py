"""Station session: the exercise state machine, the time gate and the student's work.

Transitions are guarded in code, not in a prompt (technical design §5).
The student view never includes teacher_* data or the answer key.
"""
from __future__ import annotations

import itertools
import json
import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import brains, content, diagnosis, guidance
from .ingest import Recording

STATES = ["THEORY", "PREDICT", "OBSERVE", "HYPOTHESIZE", "EVIDENCE", "REASON",
          "RECHECK", "EXIT", "CLOSED"]
# All eight steps on the stepper (UI plan, item 15: recheck and exit are steps of their own).
STEP_OF = {"THEORY": 0, "PREDICT": 1, "OBSERVE": 2, "HYPOTHESIZE": 3, "EVIDENCE": 4,
           "REASON": 5, "RECHECK": 6, "EXIT": 7, "CLOSED": 7}
STEPS = ["רקע", "תחזית", "צפייה", "השערה", "ראיות", "נימוק", "בדיקה חוזרת", "סיום"]
NEXT_BY_ADVANCE = {"THEORY": "PREDICT", "PREDICT": "OBSERVE", "OBSERVE": "HYPOTHESIZE",
                   "HYPOTHESIZE": "EVIDENCE", "EVIDENCE": "REASON", "RECHECK": "EXIT"}
READING_STATES = {"HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK"}
HINT_STATES = {"HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK"}
# Free questions from the background step on (round 2, 3.5): a struggling student asks where they are stuck.
ASK_STATES = HINT_STATES | {"THEORY", "PREDICT", "OBSERVE"}
HINT_QUOTA = 3
MIN_READINGS = 2

MENTOR_TEXT = {
    "HYPOTHESIZE": "מה לדעתכם גרם לשינוי? בחרו השערה אחת.",
    "EVIDENCE": "איזה ערוץ יבדוק את ההשערה שלכם? פתחו ערוץ, גררו על הגרף לשנייה שמעניינת אתכם, ושמרו קריאות לפני השינוי ואחריו.",
    "REASON": "כתבו נימוק קצר וסמנו לפחות שתי קריאות. אפשר גם לבחור ״אין די ראיות״.",
    "CLOSED": "סיימתם את התרגיל. המורה יראה את היומן שלכם.",
}


# The five steps the student tablet shows (new tablet design); the teacher's card uses them too.
PHASES = ["הכנה", "רקע", "תחזית וצפייה", "חקירה", "סיכום"]
PHASE_OF_STATE = {"THEORY": 1, "PREDICT": 2, "OBSERVE": 2, "HYPOTHESIZE": 2, "EVIDENCE": 3, "REASON": 3,
                  "RECHECK": 4, "EXIT": 4, "CLOSED": 4}


def exercise_number(exercise_id: str) -> str:
    """How an exercise is named in lists: "תרגיל 3" for the numbered recording exercises; for any other
    exercise (an inquiry exercise, a generated one) the first part of its title."""
    tail = exercise_id.split("-")[-1]
    if tail.isdigit():
        return f"תרגיל {int(tail)}"
    try:
        from .flow import exercise
        return exercise(exercise_id)["title"].split("·")[0].strip()
    except KeyError:
        return exercise_id


def _sketch_direction(pts: list, stop_s: float) -> str:
    before = [y for t, y in pts if t < stop_s] or [pts[0][1]]
    after = [y for t, y in pts if t >= stop_s] or [pts[-1][1]]
    d = sum(after) / len(after) - sum(before) / len(before)
    return "up" if d > 0.1 else "down" if d < -0.1 else "same"


def _briefing(ex: dict) -> list[dict]:
    from .wellbeing import briefing
    return briefing(brains.station_type_of(ex))


def _explain(code: str) -> str:
    """Brain 1: one plain sentence per hypothesis for the "i" on the tablet."""
    from . import brains
    return (brains.knowledge()["hypotheses"].get(code) or {}).get("explain", "")


def _station_view(ex: dict) -> dict:
    """Brain 2: the screens draw the station type of this exercise (title, energy path)."""
    from . import brains
    return brains.station_view(brains.station_type_of(ex))


class GuardError(Exception):
    """A transition or action that the current state does not allow (STATE_GUARD_FAILED)."""


@dataclass
class Session:
    exercise_id: str
    recording: Recording
    clock: Callable[[], float] = time.time
    log_path: Path | None = None
    replay_speed: float = 1.0
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "THEORY"
    state_rev: int = 0
    paused: bool = False
    theory_answer: dict | None = None
    require_comprehension: bool = False                     # sessions made through the app must answer it (plan L7)
    theory_tries: int = 0                                   # answers given to the comprehension question (plan L7)
    prediction: dict | None = None
    hypothesis: str | None = None
    open_channels: list[str] = field(default_factory=list)
    readings: list[dict] = field(default_factory=list)
    hints_used: int = 0
    feedback: dict | None = None
    attempts: list[dict] = field(default_factory=list)
    exit_answer: str | None = None
    exit_check: dict | None = None                           # round 2, 3.2: marked for the teacher, not graded
    exit_retry: bool = False
    hint_policy: str = "none"                                # the lesson's: "per_hint" = hints come off the total only
    label: str = "עמדה 1"
    lesson_id: str | None = None
    hint_quota: int = HINT_QUOTA                            # set by the teacher in lesson prep (0-3)
    allow_ask: bool = True                                  # free question to the mentor allowed
    members: list[str] = field(default_factory=list)        # roster ids of the students in this group
    token: str = ""                                         # group token (cookie); never sent in student_view
    tenant_id: str = "default"                              # school / network; from the lesson or the teacher
    pinned: dict = field(default_factory=dict)
    merged_into: str | None = None                          # the teacher merged this group into another (plan A3)
    hand_at: float = 0.0                                    # "we need the teacher" pressed at (0 = not raised)
    concern: dict | None = None                             # distress or offensive words seen in free text (QA A-09)
    hold: dict | None = None                                # station on hold: hazard words or "problem at the station" (A1, L9)
    require_safety_ack: bool = False                        # lesson sessions confirm the station's safety briefing first (U7)
    safety_ack: bool = False
    require_station_check: bool = False                     # lesson sessions compare the station's displays first
    station_check: dict = field(default_factory=dict)       # channel -> "ok" | "bad" (new tablet design)
    contradiction: dict | None = None                       # expectation vs measured direction (plan L5)
    pace_limit: int = -1                                    # teacher holds the class: last step allowed (-1 = none)              # content snapshot: exercise, key, redirects, version
    teacher_message: str | None = None
    teacher_messages: list = field(default_factory=list)    # round 3: the history the student sees
    share: str = "note"                                     # round 3: what the student sees of the grade: note | grade | none
    hint_sources: list[str] = field(default_factory=list)   # "student" | "teacher", per level
    hint_texts: list[str] = field(default_factory=list)     # text actually shown, per level
    ui: dict = field(default_factory=dict)                  # round 2, 5.1: what the tablet shows survives a refresh
    moved_at: float = 0.0                                    # the group continued on another tablet (round 2, 4.7)
    merged_label: str = ""
    lesson_closed: bool = False                             # the teacher ended the lesson (round 2, 4.3)
    stopped: bool = False                                   # ...and stopped this group before it finished
    hand_reason: str = ""                                     # why the hand is up, when the group said
    offtopic_seen: int = 0                                   # asks before this index: the teacher marked "handled"
    reflection: dict | None = None                           # item 5: the group's personal wrap-up, written once
    hint_origin: list[str] = field(default_factory=list)    # "llm" | "static", per level (teacher hints: static)
    asks: list[dict] = field(default_factory=list)          # free questions and mentor replies
    mentor_reply: dict | None = None
    tutor: object = None                                    # lab.tutor.Tutor, or None for static texts only
    teacher_scores: list | None = None                      # rubric confirmed by the teacher (0-2 per aspect)
    teacher_note: str = ""
    extension_answer: dict | None = None                    # the optional extension question after the exercise (plan L10)
    simple: bool = False                                    # simple display: larger text, fewer channels (plan U3)
    level: str = ""                                         # docs/19: the lesson's syllabus level
    scores_locked: bool = False                             # the teacher locked the grade (plan U8)
    channel_opens: list[dict] = field(default_factory=list)  # {channel, hints_used}
    events: list[dict] = field(default_factory=list)          # timeline for the teacher
    state_entered: float = 0.0
    _observe_started: float | None = None
    _recheck_started: float | None = None
    _paused_at: float | None = None
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    def __post_init__(self):
        if not self.pinned:
            self.pinned = content.snapshot(self.exercise_id)
        ex = self.ex
        self.open_channels = list(ex["initial_channels"])
        self.state_entered = self.clock()
        # Random alias per session, so students cannot pass answers by run name (Brain 3).
        self.alias = f"הרצה {random.choice('אבגדהזחטכלמנסעפקרשת')}־{random.randint(1, 9)}"
        self._log("session.opened", exercise=self.exercise_id, recording=self.recording.run_id,
                  content_version=self.content_version)

    # ---------- helpers ----------
    @property
    def ex(self) -> dict:
        return self.pinned["exercise"]

    @property
    def key(self) -> dict:
        """Answer key of this session's content version (server side only)."""
        return self.pinned["key"]

    @property
    def redirects(self) -> dict:
        return self.pinned["redirects"]

    @property
    def content_version(self) -> str:
        return self.pinned.get("version", "")

    def _log(self, type_: str, **payload):
        self.events.append({"at": self.clock(), "state": self.state, "type": type_, **payload})
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"session": self.id, "ts": time.time(), "state": self.state,
                                    "type": type_, **payload}, ensure_ascii=False) + "\n")

    def _require(self, *states: str):
        if self.hold:
            raise GuardError("station on hold")
        if self.state not in states:
            raise GuardError(f"not allowed in {self.state}")
        if self.paused:
            raise GuardError("paused by teacher")
        if self.stopped:
            raise GuardError("the lesson ended")

    def _go(self, new: str):
        if new == "RECHECK" and self.ex["stop_s"] >= self.recording.duration:
            new = "EXIT"                 # nothing left to play after the stop point (EX-05)
        old, self.state = self.state, new
        self.state_rev += 1
        self.state_entered = self.clock()
        self.teacher_message = None
        self.mentor_reply = None
        if new == "OBSERVE":
            self._observe_started = self.clock()
        if new == "RECHECK":
            self._recheck_started = self.clock()
        self._log("state.changed", **{"from": old, "to": new})

    # ---------- time gate ----------
    def visible_t(self) -> int:
        """Last second of the recording the student may see now (-1 = nothing yet)."""
        stop, end = self.ex["stop_s"], self.recording.duration
        if self.state in ("THEORY", "PREDICT"):
            return -1
        now = self._paused_at if self._paused_at is not None else self.clock()   # replay freezes while paused
        if self.state == "OBSERVE":
            elapsed = (now - self._observe_started) * self.replay_speed
            return min(stop, int(elapsed))
        if self.state in ("HYPOTHESIZE", "EVIDENCE", "REASON"):
            return stop
        elapsed = (now - (self._recheck_started or now)) * self.replay_speed
        return min(end, stop + int(elapsed))

    def phase(self) -> int:
        """0-4: the step of the tablet this group is on (preparation counts while it is still to be done)."""
        if self.state == "THEORY" and ((self.require_safety_ack and not self.safety_ack)
                                       or (self.require_station_check and not self.station_checked())):
            return 0
        return PHASE_OF_STATE[self.state]

    def time_in_state(self) -> float:
        """Seconds in the current phase as the teacher sees it (round 3, docs/18). THEORY holds two phases
        (preparation, then cards and the comprehension question); counting from the state made "7:32 in step" right after a new phase."""
        ph = self.phase()
        if getattr(self, "_phase_seen", None) != (self.state, ph):
            if getattr(self, "_phase_seen", None) is not None and self._phase_seen[0] == self.state:
                self._phase_at = self.clock()
            else:
                self._phase_at = self.state_entered
            self._phase_seen = (self.state, ph)
        return self.clock() - max(self.state_entered, getattr(self, "_phase_at", self.state_entered))

    # ---------- "we need the teacher" (UI plan, item 5) ----------
    def raise_hand(self, on: bool, reason: str = ""):
        if on and reason:
            self.hand_reason = reason[:160]
        if on and not self.hand_at:
            self.hand_at = self.clock()
            self._log("student.hand_raised", reason=reason[:160])
        elif not on and self.hand_at:
            self.hand_at = 0.0
            self.hand_reason = ""
            self._log("student.hand_lowered")

    def hand_done(self):
        if self.hand_at:
            self._log("teacher.hand_done", waited_s=round(self.clock() - self.hand_at))
            self.hand_at = 0.0
            self.hand_reason = ""

    # ---------- teacher actions ----------
    def pause(self):
        if not self.paused:
            self.paused, self._paused_at = True, self.clock()
            self._log("teacher.paused")

    def resume(self):
        if self.paused:
            gap = self.clock() - self._paused_at
            for attr in ("_observe_started", "_recheck_started"):
                if getattr(self, attr) is not None:
                    setattr(self, attr, getattr(self, attr) + gap)
            self.paused, self._paused_at = False, None
            self._log("teacher.resumed")

    def teacher_hint(self, text: str = "") -> str:
        """The next hint of the ladder, or a hint in the teacher's own words (improvement plan U6).
        Outside the hint steps a teacher's own words go as a message."""
        text = text.strip()[:200]
        if self.hand_at and (text or self.state in HINT_STATES):
            self.hand_done()                     # round 3: an answer from the teacher lowers the hand
        if text:
            if self.state not in HINT_STATES:
                self.send_message(text)
                return text
            self.hint_sources.append("teacher")
            self.hint_texts.append(text)
            self.hint_origin.append("static")
            self._log("hint.given", level=self.hints_used, by="teacher", source="own", text=text)
            return text
        if self.state not in HINT_STATES:
            raise GuardError(f"no hints in {self.state}")
        if self.hints_used >= len(self.ex["hints"]):
            raise GuardError("no hints left")
        self.hints_used += 1
        self.hint_sources.append("teacher")
        text = self.ex["hints"][self.hints_used - 1]       # the teacher's choice: approved text as-is
        self.hint_texts.append(text)
        self.hint_origin.append("static")
        self._log("hint.given", level=self.hints_used, by="teacher", source="static", text=text)
        return text

    def send_message(self, text: str):
        text = text.strip()[:200]
        if not text:
            raise GuardError("empty message")
        self.teacher_message = text
        # Round 3 (docs/18): the student keeps every message from the teacher, in every step and in the summary.
        self.teacher_messages.append({"text": text, "at": self.clock(), "kind": "message"})
        self.teacher_messages = self.teacher_messages[-12:]
        if self.hand_at:                         # the teacher answered: the hand comes down
            self.hand_done()
        self._log("teacher.message", text=text)

    # ---------- actions ----------
    # ---------- safety at the station (improvement plan A1, L9, U7) ----------
    def acknowledge_safety(self):
        if not self.safety_ack:
            self.safety_ack = True
            self._log("student.safety_ack")

    def report_problem(self, text: str = ""):
        """The red "problem at the station" button, or hazard words in any free text."""
        if not self.hold:
            self.hold = {"at": self.clock(), "text": text.strip()[:200], "source": "words" if text.strip() else "button"}
            self._log("student.hazard", source=self.hold["source"], text=self.hold["text"])

    def release_hold(self):
        if self.hold:
            self._log("teacher.hold_released", waited_s=round(self.clock() - self.hold["at"]))
            self.hold = None

    def check_items(self) -> list[dict]:
        from .setup import station_check
        return station_check(self.exercise_id, brains.station_type_of(self.ex))

    def station_checked(self) -> bool:
        items = self.check_items()
        return all(self.station_check.get(i["key"]) == "ok" for i in items)

    def check_station(self, key: str, result: str | None):
        """The group compares one value on the station's display with the expected one. A mismatch
        calls the teacher (the hand goes up) and shows on the teacher's card until it is fixed."""
        if self.state != "THEORY":
            raise GuardError(f"not allowed in {self.state}")
        if key not in {i["key"] for i in self.check_items()} or result not in ("ok", "bad", None):
            raise GuardError("unknown check")
        if result is None:
            self.station_check.pop(key, None)
        else:
            self.station_check[key] = result
        self._log("student.station_check", channel=key, result=result)
        if result == "bad":
            item = next(i for i in self.check_items() if i["key"] == key)
            self.raise_hand(True, reason=f"בבדיקת העמדה לא תאם: {item['what']} (צפוי {item['expect']})")

    def answer_theory(self, choice: int) -> bool:
        self._require("THEORY")
        if self.require_safety_ack and not self.safety_ack:
            raise GuardError("confirm the safety briefing first")
        if self.require_station_check and not self.station_checked():
            raise GuardError("check the station first")
        ok = diagnosis.check_theory(self.key, choice)
        if not self.theory_answer or self.theory_answer["choice"] != choice:
            self.theory_tries += 1
        self.theory_answer = {"choice": choice, "correct": ok}
        self._log("theory.answered", choice=choice, correct=ok)
        return ok

    def submit_prediction(self, directions: dict[str, str], text: str = "", sketch: dict | None = None):
        """Directions per channel, and optionally a finger sketch per channel (UI plan, item 14):
        [[t, y], ...] with t in seconds and y from 0 (low) to 1 (high). A sketch without a direction
        gives the direction itself: the level after the stop point against the level before it."""
        self._require("PREDICT")
        allowed = set(self.ex["predict"]["channels"])
        clean = {k: v for k, v in directions.items() if k in allowed and v in ("up", "down", "same")}
        sketches = {}
        for k, pts in (sketch or {}).items():
            if k not in allowed or not isinstance(pts, list):
                continue
            ok = []
            for p in pts[:120]:
                try:
                    t, y = float(p[0]), float(p[1])
                except (TypeError, ValueError, IndexError):
                    continue
                if 0 <= t <= self.recording.duration and 0 <= y <= 1:
                    ok.append([round(t, 2), round(y, 3)])
            if len(ok) >= 2:
                sketches[k] = sorted(ok)
                if k not in clean:
                    clean[k] = _sketch_direction(sketches[k], self.ex["stop_s"])
        if not clean and not text.strip():
            raise GuardError("empty prediction")
        self.prediction = {"directions": clean, "text": text.strip()[:300]}
        if sketches:
            self.prediction["sketch"] = sketches
        self._log("prediction.submitted", **self.prediction)

    def choose_hypothesis(self, code: str):
        self._require("HYPOTHESIZE", "EVIDENCE", "REASON")
        if code not in self.ex["hypothesis_options"]:
            raise GuardError("unknown hypothesis")
        after = self.contradiction
        if code != self.hypothesis and self.feedback and not self.feedback.get("passed"):
            self.feedback = None             # round 3: feedback on the old hypothesis no longer applies
        self.hypothesis = code
        self.contradiction = None
        self._log("hypothesis.chosen", code=code, after_contradiction=bool(after))

    def open_channel(self, key: str, expectation: str | None = None):
        self._require("OBSERVE", "HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK")
        if key not in self.ex["openable_channels"] and key not in self.ex["initial_channels"]:
            raise GuardError("channel not available in this exercise")
        if key not in self.open_channels:
            self.open_channels.append(key)
            self.channel_opens.append({"channel": key, "hints_used": self.hints_used})
            self._log("channel.opened", channel=key, expectation=expectation, hints_used=self.hints_used)
            # Plan L5: a mismatch between what the group expected and what was measured becomes a question.
            if expectation and self.state in ("EVIDENCE", "REASON") and self.visible_t() >= self.ex["windows"]["after"][1]:
                c = guidance.contradiction(key, expectation, self.direction(key))
                if c:
                    self.contradiction = c
                    self._log("contradiction.seen", **{k: v for k, v in c.items() if k != "text"})

    def dismiss_contradiction(self):
        """The group keeps its hypothesis after the question (that is allowed: it is a question)."""
        if self.contradiction:
            self._log("contradiction.kept", channel=self.contradiction["channel"], hypothesis=self.hypothesis)
            self.contradiction = None

    def close_channel(self, key: str):
        if key in self.open_channels and key not in self.ex["initial_channels"]:
            self.open_channels.remove(key)
            self._log("channel.closed", channel=key)

    def add_reading(self, channel: str, t: int) -> dict:
        self._require(*READING_STATES)
        if channel not in self.open_channels:
            raise GuardError("channel is not open")
        if not 0 <= t <= self.visible_t():
            raise GuardError("that second is not visible yet")
        same = next((r for r in self.readings if r["channel"] == channel and r["t"] == t), None)
        if same:                                       # plan L6: one reading per channel and second
            return same
        r = {"id": f"r{next(self._ids)}", "channel": channel, "t": t, **self._point(channel, t)}
        self.readings.append(r)
        self._log("reading.saved", **r)
        return r

    def remove_reading(self, rid: str):
        self.readings = [r for r in self.readings if r["id"] != rid]

    def request_hint(self) -> str:
        self._require(*HINT_STATES)
        # Round 2, 4.4: the quota is the group's own requests; a hint the teacher sent does not use it up.
        if self.hint_sources.count("student") >= self.hint_quota or self.hints_used >= len(self.ex["hints"]):
            raise GuardError("no hints left")
        if self.hint_wait() > 0:                  # round 3 (decision 4): time to try between hints
            raise GuardError("wait before the next hint")
        self.hints_used += 1
        self.hint_sources.append("student")
        approved = self.ex["hints"][self.hints_used - 1]
        said = self._say(f"hint_level_{self.hints_used}", approved)
        self.hint_texts.append(said["text"])
        self.hint_origin.append(said["source"])
        self._log("hint.given", level=self.hints_used, by="student", source=said["source"],
                  text=said["text"], failures=said["failures"])
        return said["text"]

    def _check_wellbeing(self, text: str, where: str) -> str | None:
        """QA A-09: words of distress or offensive language in free text reach the teacher at once,
        whatever the AI provider. Returns the kind found, or None."""
        from .wellbeing import scan
        kind = scan(text, brains.station_type_of(self.ex))
        if kind == "hazard":
            self.report_problem(text)
            return kind
        if kind and not (self.concern or {}).get("kind") == "distress" \
                and not (kind == "struggling" and (self.concern or {}).get("kind") == "offensive"):
            self.concern = {"kind": kind, "at": self.clock(), "text": text.strip()[:200], "where": where}
            self._log("student.concern", kind=kind, where=where)
        return kind

    def concern_done(self):
        if self.concern:
            self._log("teacher.concern_done", kind=self.concern["kind"])
            self.concern = None

    def ask(self, text: str) -> dict:
        """A free question in the mentor's AskField (UI doc: up to 300 characters)."""
        self._require(*ASK_STATES)
        if not self.allow_ask:
            raise GuardError("free questions are off in this lesson")
        text = text.strip()[:300]
        if not text:
            raise GuardError("empty question")
        kind = self._check_wellbeing(text, "ask")
        if kind in ("distress", "hazard", "struggling", "offensive"):
            from .wellbeing import reply
            entry = {"q": text, "a": reply(kind), "chips": [], "intent": kind, "source": "static",
                     "state": self.state, "classification": None}
            self.asks.append(entry)
            self.mentor_reply = {"text": entry["a"], "chips": [], **self._explain(kind, "static")}
            self._log("student.asked", **entry, failures=[])
            return entry
        from . import dictionary
        known = dictionary.reply(text, self.state, list(self.key.get("leak_terms", [])), self.level)
        if known:                                      # a definition or "we did not understand": from data, no model
            reply = {"text": known["text"], "chips": known["chips"], "source": "static", "intent": known["intent"], "failures": []}
        elif self.tutor:
            reply = self.tutor.answer(self, text)
        else:
            from .tutor import GENERIC_PROBE
            reply = {"text": GENERIC_PROBE.get(self.state, GENERIC_PROBE["EVIDENCE"]), "chips": [],
                     "source": "static", "intent": "question", "failures": []}
        entry = {"q": text, "a": reply["text"], "chips": reply.get("chips", []), "intent": reply["intent"],
                 "source": reply["source"], "state": self.state,
                 "classification": reply.get("classification")}
        self.asks.append(entry)
        from .brains import INTENT_MOVE
        self.mentor_reply = {"text": reply["text"], "chips": reply.get("chips", []),
                             **self._explain(INTENT_MOVE.get(reply["intent"], "probe"), reply["source"])}
        self._log("student.asked", **entry, failures=reply.get("failures", []))
        return entry

    def _explain(self, move: str, source: str) -> dict:
        from . import brains
        prov = self.tutor.gw.provider_name if self.tutor else ""
        return brains.explain(move, source, prov, self.state)

    def _say(self, move: str, approved: str, student_text: str = "") -> dict:
        if self.tutor:
            return self.tutor.say(self, move, approved, student_text)
        return {"text": approved, "chips": [], "source": "static", "failures": []}

    HINT_GAP_S = 45

    def hint_wait(self) -> int:
        """Seconds until the group may ask for its next hint (0 = now)."""
        last = max((e["at"] for e in self.events if e["type"] == "hint.given" and e.get("by") == "student"), default=None)
        return 0 if last is None else max(0, int(self.HINT_GAP_S - (self.clock() - last)))

    def back_to_evidence(self):
        """Round 3: from the reason screen back to the graph, without sending a reason (the draft stays)."""
        self._require("REASON")
        self._go("EVIDENCE")

    def submit_reason(self, text: str, cited_ids: list[str]) -> dict:
        self._require("REASON")
        from .grading import is_reason
        if len(text.strip()) < 3:                       # QA I-04: the teacher should read a reason, not blanks
            raise GuardError("write a short reason")
        if not is_reason(text) and not brains.is_open_answer(self.hypothesis):
            raise GuardError("write a reason in words")  # improvement plan L1: "חחח" is not a reason
        if self._check_wellbeing(text, "reason") == "hazard":
            raise GuardError("station on hold")
        cited = [r for r in self.readings if r["id"] in cited_ids]
        if len(cited) < MIN_READINGS and not brains.is_open_answer(self.hypothesis):
            raise GuardError(f"cite at least {MIN_READINGS} readings")
        res = diagnosis.evaluate(self.key, self.redirects, self.hypothesis, cited, text)
        text = text.strip()[:300]
        # Round 2, 3.1: the readings are there; does the text explain them? Fixed rules, no model.
        from . import reasoncheck
        chans = sorted({c for item in self.key["evidence"] for c in item["any_of"]})
        problems = reasoncheck.check(text, key=self.key, hypothesis=self.hypothesis, readings=self.readings,
                                     ex=self.ex, actual={c: self.direction(c) for c in chans}, simple=self.simple,
                                     seen=[p["value"] for k in self.open_channels for p in self._series(k, self.visible_t())
                                           if p.get("value") is not None])
        res.teacher["text_problems"] = [p["code"] for p in problems]
        if res.passed and problems:
            res = diagnosis.Result("weak_reason", problems[0]["message"], False, None, res.teacher)
        # The classifier only informs the teacher; the decision above stays deterministic.
        cls = self.tutor.classify(self, text) if (self.tutor and text) else None
        move = {"supported": "confirm", "insufficient_valid": "confirm", "misconception": "redirect",
                "weak_reason": "weak_reason"}.get(res.outcome, "probe")
        approved = res.message
        # Plan L4: clearer on each rejection, never the cause. Every earlier rejection counts, so a group
        # that alternates between outcomes still gets a clearer message each time.
        level = 1 + sum(1 for a in self.attempts if not a.get("passed"))
        items = [i for i in self.key["evidence"] if i["label"] in res.teacher.get("missing_evidence", [])]
        station, leaks = brains.station_type_of(self.ex), list(self.key.get("leak_terms", []))
        if res.outcome == "misconception" and res.misconception:
            approved = guidance.redirect(res.misconception, approved, self.open_channels)
            approved = guidance.after_redirect(approved, level, items, station, leaks)
        elif res.outcome in ("unsupported", "not_matching") and items:
            approved = f"{approved} " + guidance.missing_message(items, level, station, leaks)
        said = self._say(move, approved, text)
        attempt = {"text": text, "cited": cited_ids, "hypothesis": self.hypothesis,
                   **res.student_view(), "message": said["text"], "source": said["source"],
                   "misconception": res.misconception, "classification": cls, "detail": res.teacher}
        self.attempts.append(attempt)
        shown = "missing_evidence" if (res.outcome in ("unsupported", "not_matching") and items) else move
        self.feedback = {**res.student_view(), "message": said["text"], **self._explain(shown, said["source"])}
        self._log("reason.evaluated", **attempt)
        if res.outcome == "weak_reason":            # round 2, 3.1: the readings are fine, only the words: write again
            self.state_rev += 1
        else:
            self._go("RECHECK" if res.passed else "EVIDENCE")
        return self.feedback

    def write_reflection(self, names: list[str] | None = None) -> dict:
        """Item 5: once the exercise is done, a short personal wrap-up for the group (written once)."""
        self._require("CLOSED")
        if self.reflection is None:
            from . import assessor
            self.reflection = assessor.reflection(self.tutor.gw if self.tutor else None, self, names)
            self._log("reflection.written", source=self.reflection["source"], failures=self.reflection["failures"])
        return self.reflection

    def extension(self) -> dict | None:
        spec = (self.ex.get("extension") or None) if self.state == "CLOSED" else None
        if not spec:
            return None
        return {"question": spec["question"], "unit": spec.get("unit", ""), "answered": self.extension_answer}

    def submit_extension(self, value: float):
        """Plan L10: a numeric question for a group that finished. Checked against the key's number; the answer
        never reaches the student's screen, only whether it was right."""
        if self.state != "CLOSED" or not self.ex.get("extension"):
            raise GuardError("no extension question")
        import math
        if not math.isfinite(float(value)):                 # round 2, 5.5: no server error on "1e309"
            raise GuardError("not a number")
        if (self.extension_answer or {}).get("correct"):
            return                                          # a right answer is not overwritten
        tries = (self.extension_answer or {}).get("tries", 0)
        if tries >= 3:
            raise GuardError("no tries left")
        k = self.key.get("extension") or {}
        ok = abs(float(value) - float(k["answer"])) <= float(k.get("tolerance", 0))
        self.extension_answer = {"value": float(value), "correct": ok, "tries": tries + 1, "left": 2 - tries}
        self._log("extension.answered", value=float(value), correct=ok)

    UI_KEYS = ("safety", "cards", "card", "predict", "reflect", "channel")

    def save_ui(self, key: str, value):
        """Round 2, 5.1: small screen state (safety ticks, cards read, a prediction not sent yet)."""
        import json
        if key not in self.UI_KEYS or len(json.dumps(value, ensure_ascii=False)) > 2000:
            raise GuardError("bad ui state")
        self.ui[key] = value

    def exit_check_of(self, text: str) -> dict:
        """{ok, concepts, wrong}: which concepts of the key the answer uses, and known wrong ideas."""
        spec = self.key.get("exit_check") or {}
        t = " ".join(text.replace("־", " ").split())
        low = t.replace(",", "")
        found = [str(c) for c in spec.get("concepts", []) if str(c) in t or str(c).replace(",", "") in low.split()]
        wrong = [str(w) for w in spec.get("wrong", []) if str(w) in t]
        words = [w for w in t.split() if len(w) > 1]
        ok = (bool(found) or not spec) and not wrong and len(words) >= 3
        return {"ok": ok, "concepts": found, "wrong": wrong}

    def submit_exit(self, text: str):
        if self._check_wellbeing(text, "exit") == "hazard":
            raise GuardError("station on hold")
        self._require("EXIT")
        if not text.strip():
            raise GuardError("empty answer")
        # Round 2, 3.2: the answer is checked against the key and marked for the teacher, not graded.
        # An answer with no concept of the exercise is sent back once with a request to explain.
        check = self.exit_check_of(text)
        if not check["ok"] and not self.exit_retry:
            self.exit_retry = True
            self._log("exit.asked_to_explain", text=text.strip()[:300])
            raise GuardError("explain the exit answer")
        self.exit_answer = text.strip()[:300]
        self.exit_check = check
        self._log("exit.answered", text=self.exit_answer, check=check)
        self._go("CLOSED")

    def advance(self):
        """Move to the next state when its guard holds (technical design: state machine)."""
        s = self.state
        nxt = NEXT_BY_ADVANCE.get(s)
        if nxt and self.pace_limit >= 0 and STEP_OF[nxt] > self.pace_limit:
            raise GuardError("held for class discussion")
        if s == "THEORY":
            self._require("THEORY")
            # Plan L7: the comprehension question is not skipped; after two wrong answers the group goes on
            # and the teacher sees a mark.
            if self.require_comprehension:
                if not (self.theory_answer and self.theory_answer["correct"]) and self.theory_tries < 2:
                    raise GuardError("answer the comprehension question first")
                if not self.theory_answer["correct"]:
                    self._log("student.theory_missed", tries=self.theory_tries)
            self._go("PREDICT")
        elif s == "PREDICT":
            self._require("PREDICT")
            if not self.prediction:
                raise GuardError("submit a prediction first")
            self._go("OBSERVE")
        elif s == "OBSERVE":
            self._require("OBSERVE")
            if self.visible_t() < self.ex["stop_s"]:
                raise GuardError("the recording has not reached the stop point")
            self._go("HYPOTHESIZE")
        elif s == "HYPOTHESIZE":
            self._require("HYPOTHESIZE")
            if not self.hypothesis:
                raise GuardError("choose a hypothesis first")
            self.feedback = None
            self._go("EVIDENCE")
        elif s == "EVIDENCE":
            self._require("EVIDENCE")
            if len(self.readings) < MIN_READINGS and not brains.is_open_answer(self.hypothesis):
                raise GuardError(f"save at least {MIN_READINGS} readings")
            self._go("REASON")            # the last feedback stays: the group writes the next reason with it in view
        elif s == "RECHECK":
            self._require("RECHECK")
            if not any(r["t"] > self.ex["stop_s"] for r in self.readings):
                raise GuardError("save a reading after the stop point")
            self._go("EXIT")
        else:
            raise GuardError(f"cannot advance from {s}")

    # ---------- data ----------
    def _point(self, channel: str, t: int) -> dict:
        meta = content.channel_index()[channel]
        sample = self.recording.samples[t]
        value = sample.values[channel]
        quality = "ok"
        age = 0
        if meta.get("quality") and sample.flags.get(meta["quality"]) not in (None, "ok"):
            quality = sample.flags[meta["quality"]]
        if meta.get("source_time") and sample.flags.get(meta["source_time"]):
            from .ingest import _parse_time
            age = int((sample.timestamp - _parse_time(sample.flags[meta["source_time"]])).total_seconds())
        if value is None:
            quality = "missing"
        elif age > 1 and quality == "ok":
            quality = "stale"
        return {"value": value, "unit": meta["unit"], "quality": quality, "age_s": age,
                "name": meta["name"]}

    def _series(self, channel: str, upto: int) -> list[dict]:
        return [{"t": t, **{k: v for k, v in self._point(channel, t).items() if k in ("value", "quality", "age_s")}}
                for t in range(0, upto + 1)]

    def prediction_checks(self) -> list[dict]:
        """Each predicted direction against what the recording really did (before vs after window).
        Used by the group's summary and by the rubric (improvement plan L1)."""
        idx = content.channel_index()
        checks = []
        for ch, said in ((self.prediction or {}).get("directions") or {}).items():
            real = self.direction(ch)
            if real is None:
                continue
            checks.append({"key": ch, "channel": idx[ch]["name"], "predicted": said, "actual": real, "match": said == real})
        return checks

    def direction(self, ch: str) -> str | None:
        """What the recording really did on this channel: mean of the "after" window against the
        "before" window, with a 2% dead band. None when a window has no good value."""
        win = self.ex["windows"]

        def mean(w):
            vals = [self._point(ch, t)["value"] for t in range(w[0], min(w[1], len(self.recording.samples) - 1) + 1)]
            vals = [v for v in vals if v is not None]
            return sum(vals) / len(vals) if vals else None

        a, b = mean(win["before"]), mean(win["after"])
        if a is None or b is None:
            return None
        rel = (b - a) / max(abs(a), 1e-9)
        return "up" if rel > 0.02 else "down" if rel < -0.02 else "same"

    def behaviors(self) -> dict:
        """Round 3 (docs/18): facts about what this group did, for a wrap-up that matches its work."""
        checks = self.prediction_checks() if self.prediction else []
        chans = self.ex["predict"]["channels"]
        dirs = (self.prediction or {}).get("directions") or {}
        rejected = [a for a in self.attempts if not a.get("passed")]
        first_hint = next((e["at"] for e in self.events if e["type"] == "hint.given" and e.get("by") == "student"), None)
        first_open = next((o["at"] for o in getattr(self, "channel_opens", []) if "at" in o), None)
        return {
            "predicted_all": all(c in dirs for c in chans),
            "no_prediction": not all(c in dirs for c in chans),
            "prediction_matched": bool(checks) and all(c["match"] for c in checks),
            "wrong_prediction": bool(checks) and not all(c["match"] for c in checks),
            "first_try": bool(self.attempts) and bool(self.attempts[0].get("passed")),
            "persisted": bool(rejected) and any(a.get("passed") for a in self.attempts),
            "rejected_missing": any((a.get("detail") or {}).get("missing_evidence") for a in rejected),
            "weak_wording": any(a.get("outcome") == "weak_reason" for a in rejected),
            "hint_before_trying": first_hint is not None and (first_open is None or first_hint < first_open),
            "deciding_before_hint": any(o.get("hints_used", 1) == 0 for o in getattr(self, "channel_opens", [])
                                        if o["channel"] not in self.ex["initial_channels"]),
            "rechecked": any(r["t"] > self.ex["stop_s"] for r in self.readings),
        }

    def wrap_up(self) -> dict:
        """{did_well, improve, reflect_question} from behaviors() and content/brains/assist.yaml."""
        from .assessor import texts
        b, t = self.behaviors(), texts()
        pick = lambda table: next((v for k, v in table.items() if k != "default" and b.get(k)), table["default"])
        return {"did_well": pick(t["did_well_by"]), "improve": pick(t["improve_by"]), "reflect_question": pick(t["reflect_by"])}

    def summary(self) -> dict | None:
        """Short wrap-up for the group once the exercise is done (UI plan, item 17)."""
        if self.state != "CLOSED":
            return None
        checks = self.prediction_checks()
        passed = next((a for a in self.attempts if a.get("passed")), None)
        decisive = [f"{r['name']} בשנייה {r['t']}" for r in self.readings if passed and r["id"] in passed.get("cited", [])]
        tip = self.wrap_up()["improve"]                  # round 3: only what is true of this group
        return {"cause": content.exercises()["hypotheses"].get(self.hypothesis, ""), "decisive": decisive,
                "right": self.hypothesis == self.key["cause"],
                "prediction_checks": checks, "attempts": len(self.attempts), "hints": self.hint_sources.count("student"),
                "teacher_hints": self.hint_sources.count("teacher"), "tip": tip}

    def student_view(self) -> dict:
        ex, upto = self.ex, self.visible_t()
        idx = content.channel_index()
        cats = content.exercises()
        chk = brains.check_for(ex["check"], self.level)          # docs/19: the question in the level's words
        hyp_names = cats["hypotheses"]
        available = list(dict.fromkeys(ex["initial_channels"] + ex["openable_channels"]))
        groups = []
        for g in content.channels()["groups"]:
            items = [{"key": c["key"], "name": c["name"], "unit": c["unit"], "info": c.get("info", ""),
                      "open": c["key"] in self.open_channels}
                     for c in g["channels"] if c["key"] in available]
            if items:
                groups.append({"id": g["id"], "title": g["title"], "channels": items})
        mentor = {
            # Round 2, 5.4: the exercise's goal can name the answer (EX-05), so the tablet never gets it.
            "THEORY": "קראו את הכרטיסים, וענו על שאלת ההבנה.", "PREDICT": ex["predict"]["prompt"], "OBSERVE": ex["observe_prompt"],
            "RECHECK": ex["recheck_prompt"],
            "EXIT": (ex.get("exit_question_simple") if self.simple else None) or ex["exit_question"],
        }.get(self.state, MENTOR_TEXT.get(self.state, ""))
        return {
            "id": self.id, "state": self.state, "state_rev": self.state_rev, "paused": self.paused,
            "step": STEP_OF[self.state], "steps": STEPS,
            # The student sees only the exercise number: names can give the answer away (teacher decision).
            "exercise": {"id": self.exercise_id, "number": exercise_number(self.exercise_id),
                         "status": ex["status"], "stop_s": ex["stop_s"],
                         "duration": self.recording.duration, "windows": ex["windows"],
                         # docs/19: the card as written for the lesson's level (brain 1, syllabus layer)
                         "cards": [{"id": k, **brains.card_for(k, cats["knowledge_cards"][k], self.level, self.simple)}
                                  for k in ex["cards"]],
                         "check": {"question": chk["question"], "choices": chk["choices"],
                                   "highlight_card": chk["highlight_card"],
                                   # after the second wrong answer, how to get to it (never the answer itself)
                                   "explain": chk.get("explain") if self.theory_tries >= 2 and not
                                              (self.theory_answer or {}).get("correct") else None},
                         "predict_channels": [{"key": k, "name": idx[k]["name"], "gender": idx[k].get("gender", "m")}
                                              for k in ex["predict"]["channels"]],
                         "hypotheses": [{"code": h, "label": hyp_names[h], "explain": _explain(h), "kind": brains.hypothesis_kind(h)} for h in ex["hypothesis_options"]]},
            "recording": {"alias": self.alias, "origin": self.recording.data_origin,
                          "runs": [{"from": i * 40, "label": f"הרצה {'אבגד'[i]}"}
                                   for i in range(len(self.recording.run_id.split("+")))]},
            "visible_t": upto,
            "groups": groups,
            "series": {k: {"name": idx[k]["name"], "unit": idx[k]["unit"], "points": self._series(k, upto)}
                       for k in self.open_channels} if upto >= 0 else {},
            "readings": self.readings,
            "hints": {"used": self.hints_used, "quota": self.hint_quota,
                      "wait": self.hint_wait(),
                      "left": max(0, min(self.hint_quota - self.hint_sources.count("student"), len(self.ex["hints"]) - self.hints_used)),
                      "given": self.hint_texts,
                      "sources": self.hint_sources,
                      "why": [self._explain("hint" if src == "student" else "teacher_hint",
                                            self.hint_origin[i] if i < len(self.hint_origin) else "static")
                              for i, src in enumerate(self.hint_sources)]},
            "note_from_teacher": self.teacher_message,
            "messages": [m["text"] for m in self.teacher_messages],     # from the teacher, all of them
            # Round 3: once the teacher confirmed the grade, the student sees the note (and the grade if she chose).
            "from_teacher": ({"note": self.teacher_note or "",
                              "total": (sum(x or 0 for x in self.teacher_scores) if self.share == "grade" else None)}
                             if self.teacher_scores is not None and self.share != "none"
                             and (self.teacher_note or self.share == "grade") else None),
            "hand": bool(self.hand_at),
            "hold": bool(self.hold),
            "contradiction": {"text": self.contradiction["text"], "channel": self.contradiction["channel"]}
                             if self.contradiction and self.state in ("EVIDENCE", "REASON") else None,
            "min_readings": 0 if brains.is_open_answer(self.hypothesis) else MIN_READINGS,
            "safety": {"required": self.require_safety_ack, "acked": self.safety_ack,
                       "briefing": _briefing(ex)},
            "station_check": {"required": self.require_station_check, "done": self.station_checked(),
                              "items": [{**i, "result": self.station_check.get(i["key"])} for i in self.check_items()]},
            "summary": self.summary(),
            "lesson_closed": self.lesson_closed, "stopped": self.stopped,
            "ui": self.ui, "theory_tries": self.theory_tries,
            "chat": [{"q": a["q"], "a": a["a"]} for a in self.asks[-3:]],     # round 2, 5.2: the question above the answer
            "merged_into": {"id": self.merged_into, "label": self.merged_label} if self.merged_into else None,
            "reflection": ({k: self.reflection[k] for k in ("report", "source", "source_label")}
                           if self.reflection and self.state == "CLOSED" else None),
            "extension": self.extension(),
            "simple": self.simple,
            "glossary": [g for g in brains.glossary_for(self.level) if g["taught"]],      # docs/20: the level's words
            "station": _station_view(ex),
            "held": self.pace_limit >= 0 and STEP_OF[self.state] >= self.pace_limit and self.state in NEXT_BY_ADVANCE,
            "mentor_reply": self.mentor_reply,
            "can_ask": self.allow_ask and self.state in ASK_STATES,
            "practice": self.lesson_id is None,                 # no lesson: the screen offers a way home
            "label": self.label,
            "mentor": mentor,
            "feedback": self.feedback,
            "theory_answer": self.theory_answer,
            "prediction": self.prediction,
            "hypothesis": self.hypothesis,
            "exit_answer": self.exit_answer,
        }
