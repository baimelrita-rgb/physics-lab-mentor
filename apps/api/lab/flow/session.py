"""The flow skeleton (docs/21, section 6; docs/23, stage 4).

One session class runs every inquiry exercise: eight phases in a fixed order, each active or skipped,
configured by the exercise's archetype. A phase moves on when its advance rule (data) holds after an
action of the group; the run clock runs or holds by phase. Records are event-sourced: every entry carries
`by` and `origin` (student / mentor / measurement), so the teacher's timeline, the rubric and a replay all
come from one log.

Nothing here knows a station, a channel or a hypothesis: they come from the exercise, its archetype,
the station file and the scenario.
"""
from __future__ import annotations

import random
import re
import time
import uuid
from typing import Callable

from ..ai_provider import ANSWER_REQUEST
from .. import brains, measure, tests_plan, wellbeing
from ..expr import evaluate  # noqa: F401  (templates use plain slots; expressions stay in the model)
from ..hypotheses import normalize
from ..reasoncheck import _match, _tokens, to_number
from ..run import ActionError, RecordingSource, RunEngine, SimSource, scenario as load_scenario
from . import loader
from .predicates import holds

PHASES = ["prep", "task", "baseline", "change", "hypothesize", "test", "verify", "conclude"]


class FlowError(ValueError):
    """An action the current phase does not allow, with the reasons (Hebrew) and the mentor trigger."""

    def __init__(self, reasons: list[str], trigger: str | None = None):
        super().__init__("; ".join(reasons))
        self.reasons, self.trigger = reasons, trigger


def new_token() -> str:
    return uuid.uuid4().hex


class FlowSession:
    kind = "flow"

    def __init__(self, exercise_id: str, *, label: str = "עמדה", lesson_id: str | None = None,
                 clock: Callable[[], float] = time.time, recordings: dict | None = None, speed: float = 1.0,
                 level: str = "", simple: bool = False, modules: list[str] | None = None,
                 docs: dict | None = None, hint_quota: int = 3, first_exercise: bool = True,
                 scaffold_override: dict | None = None):
        """docs: in-memory content {exercise, archetype?, scenario?, station?}, for a proposal of the
        generator and the simulated student; a session of a lesson always reads the content files."""
        self._docs = docs or {}
        self.hint_quota, self.first_exercise = hint_quota, first_exercise
        self.scaffold_override = dict(scaffold_override or {})
        self.id = uuid.uuid4().hex[:12]
        self.exercise_id, self.label, self.lesson_id = exercise_id, label, lesson_id
        self.clock, self.level, self.simple, self.modules = clock, level, simple, list(modules or [])
        self.token, self.tenant_id, self.members = "", "default", []
        self.created = clock()
        self.ex = self._docs.get("exercise") or loader.exercise(exercise_id)
        self.archetype = self._docs.get("archetype") or loader.archetype(self.ex["archetype"])
        self.station = self._docs.get("station") or brains.station(self.ex["station"])
        self.window_s = float(self.archetype.get("window_s", 5))
        self.alias = f"הרצה {random.choice('אבגדהזחטכלמנסעפקרשת')}־{random.randint(1, 9)}"
        self.rec: dict = {"signals": [], "task_reason": "", "predictions": [], "windows": [], "snapshots": [],
                          "refused": [], "hypotheses": [], "plans": [], "runs": [], "verdicts": [],
                          "conclusion": None, "transfer": None, "transfer_tries": 0, "ended": None,
                          "mentor": None, "log": [], "teacher_ok": {}}
        self._recordings = recordings or {}
        self.engine = self._build_engine(speed)
        self.phase = self.active_phases()[0]
        self._enter(self.phase)

    # ---------------------------------------------------------------- set-up
    def _build_engine(self, speed: float) -> RunEngine:
        src = self.ex["source"]
        if src["kind"] == "sim":
            source = SimSource(self.station, getattr(self, "_docs", {}).get("scenario") or load_scenario(src["scenario"]))
        elif src["kind"] == "recording":
            from ..ingest import resolve
            rec = resolve(self._recordings, src["run"])
            if rec is None:
                raise FlowError([f"ההקלטה {src['run']} לא נמצאה"])
            source = RecordingSource(self.station, rec)
        else:
            raise FlowError(["עמדה חיה עוד לא נתמכת בשלד"])
        return RunEngine(source, self.clock, speed)

    def phase_cfg(self, key: str) -> dict:
        base = dict(self.archetype["phases"].get(key) or {})
        base.update((self.ex.get("phases") or {}).get(key) or {})
        return base

    def active_phases(self) -> list[str]:
        return [p for p in PHASES if self.phase_cfg(p).get("active")]

    def step_types(self, key: str | None = None) -> list[str]:
        return [s["type"] for s in self.phase_cfg(key or self.phase).get("steps", [])]

    def step_config(self, step_type: str, key: str | None = None) -> dict:
        return next((s.get("config") or {} for s in self.phase_cfg(key or self.phase).get("steps", []) if s["type"] == step_type), {})

    def row_label(self, role: str) -> str:
        """How a saved measurement is called on the tablet (the capture step's label in the archetype)."""
        for p in PHASES:
            for st in self.phase_cfg(p).get("steps", []):
                if st["type"] == "capture" and (st.get("config") or {}).get("role") == role:
                    return (st.get("config") or {}).get("label") or self.phase_cfg(p).get("title", role)
        return role

    def required_signals(self) -> list[str]:
        return list((self.ex.get("signals") or {}).get("required", []))

    def suggested_signals(self) -> list[str]:
        return list((self.ex.get("signals") or {}).get("suggested", []))

    def current_hypotheses(self) -> list[dict]:
        return self.rec["hypotheses"][-1]["items"] if self.rec["hypotheses"] else []

    def window_by_role(self, role: str) -> dict | None:
        ws = [w for w in self.rec["windows"] if w.get("role") == role and w.get("stable")]
        return ws[-1] if ws else None

    # ---------------------------------------------------------------- records
    def _log(self, type_: str, by: str = "student", origin: str = "student", **data):
        self.rec["log"].append({"t_run": round(self.engine.now(), 3), "at": self.clock(), "type": type_,
                                "phase": self.phase, "by": by, "origin": origin, **data})

    def _say(self, trigger: str | None, text: str | None = None, **slots):
        """The mentor's message: a trigger text of the archetype, or the phase prompt. Templates are
        filled from the run and the exercise ({window_s}, …)."""
        t = (self.archetype.get("triggers") or {}).get(trigger or "", {})
        msg = self._fill(text or t.get("text") or self.phase_cfg(self.phase).get("prompt", ""), **slots)
        if trigger:
            self._action_said = msg        # a trigger's question stays when the same action enters a new phase
        elif getattr(self, "_action_said", None) and msg:
            msg = f"{self._action_said} {msg}"
            self._action_said = None
        msg, source = self._phrase(t.get("move", "probe"), msg)
        self.rec["mentor"] = {"text": msg, "trigger": trigger, "move": t.get("move", "probe"),
                              **brains.explain(t.get("move", "probe"), source, getattr(getattr(self, "tutor", None), "gw", None)
                                               and self.tutor.gw.provider_name or "")}
        self._log("mentor.said", by="mentor", origin="mentor", trigger=trigger, text=msg, source=source)

    def _fill(self, raw: str, **slots) -> str:
        values = {"window_s": f"{self.window_s:g}", **{k: str(v) for k, v in slots.items()}}
        return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), raw)

    def _facts(self) -> list[str]:
        """What the model may use: the group's own saved measurements, nothing else (docs/21, section 10.2)."""
        out = []
        for w in self.rec["windows"]:
            for ch, stat in (w.get("channels") or {}).items():
                if isinstance(stat.get("mean"), (int, float)):
                    out.append(f"{self.row_label(w['role'])}: {measure.channel_meta(self.station, ch)['name']} = "
                               f"{measure.fmt(self.station, ch, stat['mean'])}")
        return out

    def _phrase(self, move: str, approved: str) -> tuple[str, str]:
        """With an AI key, the gateway rephrases the approved text for the lesson's level; the validator of
        the gateway checks numbers and leak words, and any failure keeps the approved text."""
        tutor = getattr(self, "tutor", None)
        if not approved or tutor is None or not tutor.live:
            return approved, "static"
        pack = brains.for_level(self.level, [])
        leaks = list(brains.knowledge()["hypotheses"].get((self.ex.get("key") or {}).get("cause", ""), {}).get("leak_terms", []))
        out, _fails = tutor.gw.phrase(move=move, state=self.phase, approved=approved, facts=self._facts(), student_text="",
                                      forbidden=leaks, misconceptions=[], max_sentences=int(pack["style"].get("max_sentences", 2)),
                                      audience={"level": pack["level"]["label"], **pack["style"]},
                                      station=brains.describe_station(self.station["id"]))
        return (out["text"].strip(), "llm") if out else (approved, "static")

    # ---------------------------------------------------------------- phases
    def _enter(self, key: str):
        self.phase = key
        self.sync_clock()
        self._log("phase.entered", by="system", origin="system", to=key)
        self._say(None)

    def sync_clock(self):
        """The run clock runs only when the phase runs it, the teacher has not paused the group and no danger
        was reported at the station (docs/22: a teacher's "stop and explain" holds the run)."""
        danger = (self.rec.get("problem") or {}).get("kind") == "danger"
        if self.rec.get("ended") or self.rec.get("paused") or danger or self.phase_cfg(self.phase).get("clock", "run") == "hold":
            self.engine.hold()
        else:
            self.engine.resume()

    def _advance(self):
        """Move on while the advance rule of the current phase holds (evidence, not a button)."""
        while self.rec["ended"] is None and holds(self.phase_cfg(self.phase).get("advance_when"), self):
            phases = self.active_phases()
            i = phases.index(self.phase)
            if i + 1 >= len(phases):
                self.rec["ended"] = "done"
                self.engine.hold()
                self._log("flow.done", by="system", origin="system")
                return
            self._enter(phases[i + 1])

    def _require(self, step: str):
        if self.rec["ended"]:
            raise FlowError(["התרגיל הסתיים"])
        if step not in self.step_types():
            raise FlowError([f"הפעולה הזו לא שייכת לשלב ״{self.phase_cfg(self.phase).get('title', self.phase)}״"])

    def _scan(self, *texts: str):
        for t in texts:
            if t and wellbeing.scan(t, self.station["id"]):
                self._log("wellbeing", kind=wellbeing.scan(t, self.station["id"]), text=t[:200])

    # ---------------------------------------------------------------- actions
    def act(self, name: str, data: dict) -> None:
        fn = {"task": self.do_task, "capture": self.do_capture, "predict": self.do_predict,
              "hypotheses": self.do_hypotheses, "plan": self.do_plan, "confirm": self.do_confirm,
              "conclude": self.do_conclude, "transfer": self.do_transfer, "loop": self.do_loop,
              "end_open": self.do_end_open, "hand": self.do_hand, "problem": self.do_problem,
              "hint": self.do_hint, "ask": self.do_ask}.get(name)
        if fn is None:
            raise FlowError([f"פעולה לא מוכרת: {name}"])
        self._action_said = None
        fn(data or {})
        self._advance()
        self._action_said = None

    def do_task(self, d: dict):
        self._require("choose_signals")
        roles = [r for r in d.get("signals", []) if r in self.selectable_roles()]
        missing = [r for r in self.required_signals() if r not in roles]
        reason = " ".join(str(d.get("reason", "")).split())[:300]
        self._scan(reason)
        self.rec["signals"], self.rec["task_reason"] = roles, reason
        self._log("task.signals", signals=roles, reason=reason)
        if missing:
            names = "، ".join(self.role_name(r) for r in missing)
            self._say("single_signal_reason", f"כדי להבחין בין ההסברים כדאי לבחור גם: {names}. מה כל אחד מהם יכול להראות?")

    def do_predict(self, d: dict):
        self._require("predict")
        text = " ".join(str(d.get("text", "")).split())[:300]
        if not text:
            raise FlowError(["כתבו מה אתם מצפים שיקרה"])
        self._scan(text)
        self.rec["predictions"].append({"text": text, "t_run": self.engine.now(), "phase": self.phase})
        self._log("predict", text=text)

    def capture_channels(self) -> list[str]:
        """What a window measures: the chosen signals, the required ones, the roles the acceptance card
        checks, and the roles of the controls a test may change (their commanded value is checked too)."""
        control_roles = [a["role"] for a in tests_plan.actions_for(self.ex, self.station) if a.get("role")]
        roles = list(dict.fromkeys(self.rec["signals"] + self.required_signals() +
                                   list((self.ex.get("acceptance") or {}).get("hold", [])) +
                                   list(((self.ex.get("acceptance") or {}).get("tolerance") or {}).keys()) + control_roles))
        return [c for r in roles for c in self.station.get("roles", {}).get(r, [])
                if measure.channel_meta(self.station, c).get("source") != "reference" and c in self.engine.source.channels()]

    def change_times(self) -> list[float]:
        return [e.t for e in self.engine.source.events(0.0, self.engine.now())]

    def do_capture(self, d: dict):
        self._require("capture")
        cfg = self.step_config("capture")
        role, kind = cfg.get("role", d.get("role", "")), cfg.get("kind", "window")
        pts = self.engine.samples()
        now = self.engine.now()
        if kind == "window":
            t1 = float(d.get("t1", now))
            t0 = float(d.get("t0", t1 - self.window_s))
            if t1 > now + 1e-6:
                raise FlowError(["אי אפשר לסמן חלון בעתיד של ההרצה"])
            w = measure.window(self.station, pts, self.capture_channels(), t0, t1, self.change_times(), self.window_s, role)
            if "await_change" in self.step_types() and not self._differs_from_baseline(w):
                w.reasons.append("עוד לא רואים שינוי לעומת מדידת הבסיס. המשיכו לעקוב")
                w.stable = False
            if role == "verify" and self.rec["runs"] and t0 < self.rec["runs"][-1]["t_run"] - 1e-6:
                w.reasons.append("החלון מתחיל לפני שהבדיקה בוצעה")
                w.stable = False
            doc = {**w.to_dict(), "id": f"w{len(self.rec['windows']) + len(self.rec['refused']) + 1}", "by": "student"}
            if not w.stable:
                self.rec["refused"].append(doc)
                self._log("capture.refused", role=role, t0=t0, t1=t1, reasons=w.reasons)
                trig = "transition_point" if any("שינוי" in r or "משתנים" in r or "עולה או יורד" in r for r in w.reasons) else "missing_info"
                self._say(trig) if trig == "transition_point" else self._say(None, w.reasons[0])
                raise FlowError(w.reasons, trig)
            self.rec["windows"].append(doc)
            self._log("capture.saved", role=role, t0=t0, t1=t1, origin="measurement")
            if role == "baseline":
                self.engine.mark("baseline_saved")
            if role == "verify":
                self._verify(doc)
        else:
            s = measure.snapshot(self.station, pts, self.capture_channels(), float(d.get("t", now)), d.get("label") or role)
            if s is None:
                raise FlowError(["אין עדיין נתונים בשנייה הזו"])
            self.rec["snapshots"].append({**s.to_dict(), "id": f"s{len(self.rec['snapshots']) + 1}"})
            self._log("capture.saved", role=role, t=s.t, origin="measurement")

    def _differs_from_baseline(self, w) -> bool:
        """A comparison point must show a change: a level or state that differs, or a value that moved more
        than twice its stable band (brain 2). Without a baseline there is nothing to compare."""
        base = self.window_by_role("baseline")
        if not base:
            return True
        for ch, stat in w.channels.items():
            b = (base["channels"].get(ch) or {}).get("mean")
            v = stat.mean
            if isinstance(v, str) or isinstance(b, str):
                if v != b:
                    return True
            elif isinstance(v, (int, float)) and isinstance(b, (int, float)):
                band = float(measure.sensor(self.station, ch).get("stable_band") or 0.0)
                if abs(v - b) > 2 * band:
                    return True
        return False

    def do_hypotheses(self, d: dict):
        self._require("hypothesize")
        codes = list((self.ex.get("hypotheses") or {}).get("codes", []))
        items = normalize(d.get("items", []), codes)
        self._scan(*[i["text"] for i in items], *[i["expect"] for i in items])
        leading = d.get("leading")
        if leading is not None and not (isinstance(leading, int) and 0 <= leading < len(items)):
            leading = None
        self.rec["hypotheses"].append({"items": items, "leading": leading, "t_run": self.engine.now(), "at": self.clock()})
        self._log("hypotheses.saved", items=items, leading=leading)
        need = int((self.ex.get("hypotheses") or {}).get("min_count", 2))
        if len(items) < need:
            self._say(None, f"כתבו לפחות {need} הסברים אפשריים, גם אם אחד מהם נראה לכם פחות סביר.")
        elif any(not i["expect"] for i in items):
            self._say("guess_without_evidence")

    def do_plan(self, d: dict):
        self._require("plan_test")
        try:
            plan = tests_plan.build(self, d)
        except tests_plan.PlanError as e:
            self._log("plan.refused", trigger=e.trigger, reasons=e.reasons)
            self._say(e.trigger)
            raise FlowError(e.reasons, e.trigger)
        self._scan(plan["change_mind"], str((plan["prediction"] or {}).get("text", "")))
        self.rec["plans"].append({**plan, "t_run": self.engine.now(), "at": self.clock(), "confirmed": False})
        self._log("plan.saved", action=plan["action"]["ref"], changes=plan["changes"])
        self._say(None, "קראו את כרטיס הקבלה. אם הוא מתאים למה שתכננתם, אשרו את הבדיקה. אפשר גם לערוך את ההצעה.")

    def do_confirm(self, d: dict):
        self._require("run_test")
        if not self.rec["plans"] or self.rec["plans"][-1]["confirmed"]:
            raise FlowError(["אין הצעת בדיקה שממתינה לאישור"], "test_without_prediction")
        plan = self.rec["plans"][-1]
        if self.rec.get("paused") or (self.rec.get("problem") or {}).get("kind") == "danger":
            raise FlowError(["המורה עצר/ה את הניסוי. הבדיקה תרוץ אחרי שהמורה ימשיך/תמשיך"])
        self.engine.resume()                 # the test runs on the run clock
        t = self.engine.now()
        if plan["changes"]:
            try:
                t = self.engine.apply(plan["changes"], by="student", log=f"בקשת התלמידים אושרה · {plan['action']['label']}")
            except ActionError as e:
                raise FlowError(e.reasons, "two_variables")
        plan["confirmed"] = True
        self.rec["runs"].append({"plan": len(self.rec["plans"]) - 1, "t_run": t})
        self._log("test.run", action=plan["action"]["ref"], changes=plan["changes"], t_run=t)

    def _verify(self, window: dict):
        plan = self.rec["plans"][-1]
        v = tests_plan.verdict(self, plan, window)
        self.rec["verdicts"].append({**v, "window": window["id"], "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
        self._log("verdict", origin="measurement", verdict=v["verdict"])
        if v["verdict"] == "matches":
            self._say("result_arrived")
        else:
            self._say(None, v["text"] + ". בדקו לפי הסדר: תנאי הבדיקה, תוקף החלון, ואז הערך עצמו. אפשר לשמור חלון חדש, לבדוק שוב או לעדכן את ההשערה.")

    def do_loop(self, d: dict):
        """After a verdict that is not a match: save another window, plan another test, or revise."""
        to = d.get("to")
        allowed = (self.archetype.get("loops") or {}).get("not_yet", [])
        if self.phase != "verify" or not self.rec["verdicts"] or self.rec["verdicts"][-1]["verdict"] == "matches":
            raise FlowError(["אפשר לחזור רק אחרי בדיקה שעוד לא אומתה"])
        if to not in allowed or to not in self.active_phases():
            raise FlowError(["אי אפשר לחזור לשלב הזה"])
        self._log("loop", to=to)
        if to != "verify":
            self._enter(to)

    def _numbers_with_units(self, text: str) -> int:
        words = (brains_reasoning().get("unit_words") or {})
        toks = _tokens(text)
        n = 0
        for i, tok in enumerate(toks):
            if to_number(tok) is None:
                continue
            nxt = toks[i + 1: i + 4]
            if any(_match(x, w) for x in nxt for ws in words.values() for w in ws):
                n += 1
        return n

    def do_conclude(self, d: dict):
        self._require("conclude")
        text = " ".join(str(d.get("text", "")).split())[:600]
        labels = {w["role"] for w in self.rec["windows"]} | {s.get("label") for s in self.rec["snapshots"]}
        rows = [r for r in d.get("rows", []) if r in labels]
        self._scan(text)
        n = self._numbers_with_units(text)
        words = len([t for t in _tokens(text) if re.match(r"[א-תA-Za-z]", t)])
        ok = n >= 1 and len(rows) >= 2 and words >= 8
        self.rec["conclusion"] = {"text": text, "rows": rows, "numbers_with_units": n, "ok": ok}
        self._log("conclusion", text=text, rows=rows, ok=ok)
        if not ok:
            need = []
            if n < 1:
                need.append("מספר עם יחידה")
            if len(rows) < 2:
                need.append("שתי שורות מהטבלה")
            if words < 8:
                need.append("משפט מלא")
            raise FlowError([f"חסר במסקנה: {', '.join(need)}"])
        self._say(None, (self.archetype.get("transfer") or {}).get("question", ""))

    def do_transfer(self, d: dict):
        self._require("transfer")
        if not (self.rec.get("conclusion") or {}).get("ok"):
            raise FlowError(["קודם מסקנה, אחר כך שאלת ההעברה"])
        text = " ".join(str(d.get("text", "")).split())[:600]
        self._scan(text)
        concepts = (self.archetype.get("transfer") or {}).get("concepts", [])
        toks = _tokens(text)
        hits = sorted({c for c in concepts if any(_match(t, c) for t in toks)})
        words = len([t for t in toks if re.match(r"[א-תA-Za-z]", t)])
        self.rec["transfer_tries"] += 1
        good = bool(hits) and words >= 6
        accepted = good or self.rec["transfer_tries"] >= 2          # one more try, as with the exit question
        self.rec["transfer"] = {"text": text, "concepts": hits, "good": good, "accepted": accepted}
        self._log("transfer", text=text, concepts=hits, good=good)
        if not accepted:
            raise FlowError(["הסבירו בעוד משפט איך הייתם בודקים: מה משנים ומה משאירים קבוע?"])

    def do_end_open(self, d: dict):
        missing = " ".join(str(d.get("missing", "")).split())[:300]
        if not missing:
            raise FlowError(["כתבו מה חסר: איזו מדידה או קריאה הייתה מאפשרת להכריע"], "missing_info")
        self._scan(missing)
        self.rec["ended"] = "open"
        self.rec["open_missing"] = missing
        self.engine.hold()
        self._log("flow.ended_open", missing=missing)

    def do_hand(self, d: dict):
        """'We need the teacher' (any phase). The teacher screen shows it until the teacher answers."""
        raised = bool(d.get("raised", True))
        reason = " ".join(str(d.get("reason", "")).split())[:200]
        self._scan(reason)
        self.rec["hand"] = {"raised": raised, "reason": reason, "at": self.clock()} if raised else None
        self._log("hand", raised=raised, reason=reason)

    def do_problem(self, d: dict):
        """'A problem at the station' (any phase). Danger holds the run until the teacher releases it."""
        kind = d.get("kind") if d.get("kind") in ("danger", "tablet", "other") else "other"
        text = " ".join(str(d.get("text", "")).split())[:300]
        self._scan(text)
        self.rec["problem"] = {"kind": kind, "text": text, "at": self.clock()}
        self.sync_clock()
        self._log("problem", kind=kind, text=text)

    # ---------------------------------------------------------------- mentor: hints, questions, scaffolds
    HINT_GAP_S = 45

    def hints_used(self) -> int:
        return sum(1 for e in self.rec["log"] if e["type"] == "hint")

    def hint_wait(self) -> int:
        last = max((e["at"] for e in self.rec["log"] if e["type"] == "hint"), default=None)
        return 0 if last is None else max(0, int(self.HINT_GAP_S - (self.clock() - last)))

    def do_hint(self, d: dict):
        """The archetype's hints, in order (docs/21, section 10.2): the quota and the 45 s gap of round 3."""
        hints = list(self.archetype.get("hints") or [])
        n = self.hints_used()
        if n >= min(self.hint_quota, len(hints)):
            raise FlowError(["נגמרו הרמזים. אפשר לקרוא למורה"])
        if self.hint_wait():
            raise FlowError([f"הרמז הבא בעוד {self.hint_wait()} שניות. נסו בינתיים בעצמכם"])
        text = self._fill(hints[n])
        self._log("hint", by="mentor", origin="mentor", level=n + 1, text=text)
        self.rec["mentor"] = {"text": text, "trigger": "hint", "move": "hint", **brains.explain("hint")}

    def _dict_state(self) -> str:
        return {"baseline": "EVIDENCE", "change": "EVIDENCE", "verify": "EVIDENCE", "hypothesize": "REASON",
                "test": "REASON"}.get(self.phase, "PREDICT")

    def do_ask(self, d: dict):
        """A free question. Safety first, then the dictionary layer, then the phase's approved prompt.
        (With an AI key the gateway may rephrase the approved text; the answer never comes from it.)"""
        from .. import dictionary
        text = " ".join(str(d.get("text", "")).split())[:300]
        if not text:
            raise FlowError(["כתבו שאלה"])
        kind = wellbeing.scan(text, self.station["id"])
        leaks = list(brains.knowledge()["hypotheses"].get((self.ex.get("key") or {}).get("cause", ""), {}).get("leak_terms", []))
        if kind:
            self._log("wellbeing", kind=kind, text=text)
            answer, move = wellbeing.reply(kind), kind
        elif any(w in text.lower() for w in ANSWER_REQUEST):
            # a request for the answer gets the next hint (quota and gap as on the button), never the answer
            try:
                self.do_hint({})
                answer = self.rec["mentor"]["text"]
            except FlowError as e:
                answer = f"{brains.explain('answer_request')['why']} {e.reasons[0]}"
            move = "answer_request"
        else:
            r = dictionary.reply(text, self._dict_state(), leaks)
            answer, move = (r["text"], r["intent"]) if r else (self._fill(self.phase_cfg(self.phase).get("prompt", "")), "probe")
        self.rec.setdefault("chat", []).append({"q": text, "a": answer, "move": move, "t_run": self.engine.now()})
        self.rec["chat"] = self.rec["chat"][-6:]
        self._log("ask", text=text, move=move)
        self._log("mentor.said", by="mentor", origin="mentor", trigger="ask", text=answer)
        self.rec["mentor"] = {"text": answer, "trigger": "ask", "move": move, **brains.explain(move if move in ("definition", "confusion", "answer_request") else "probe")}

    def scaffolds(self) -> dict:
        """Faded scaffolding (docs/24, choice 1): by the lesson's level from the archetype, then by history
        ("first_exercise": only while the group has not yet finished an exercise), then the teacher's override."""
        prof = dict(((self.archetype.get("scaffolds") or {}).get(self.level or brains.level(None)["id"]) or {}))
        out = {}
        for k, v in prof.items():
            out[k] = bool(self.first_exercise) if v == "first_exercise" else bool(v)
        out.update({k: bool(v) for k, v in self.scaffold_override.items()})
        return out

    def scaffold_data(self) -> dict:
        """What the active scaffolds show: a stable window, an idea bank, sentence starters, a prefilled range."""
        sc, data = self.scaffolds(), {}
        if sc.get("hypothesis_bank"):
            hyps = brains.knowledge()["hypotheses"]
            data["hypothesis_bank"] = [hyps[c]["label"] for c in (self.ex.get("hypotheses") or {}).get("codes", []) if c in hyps]
        if sc.get("starters"):
            data["starters"] = {"hypothesize": ["ייתכן ש…", "אם זה נכון, בגרף של … נראה ש…"],
                                "conclude": ["כש… השתנה מ… ל…, …", "כשהחזרנו את …, …", "לכן …"]}
        if sc.get("prefill_range"):
            data["prefill_range"] = {r: float(measure.sensor(self.station, chs[0]).get("stable_band") or 0) * 2
                                     for r, chs in self.station.get("roles", {}).items() if chs}
        return data

    # ---------------------------------------------------------------- views
    def role_name(self, role: str) -> str:
        return (self.station.get("role_names") or {}).get(role, role)

    def selectable_roles(self) -> list[str]:
        have = set(self.engine.source.channels())
        return [r for r, chs in self.station.get("roles", {}).items()
                if any(c in have and measure.channel_meta(self.station, c).get("source") != "reference" for c in chs)]

    def needs(self) -> list[dict]:
        """What the current phase still needs, in words (docs/24, choice 5)."""
        p, out = self.phase, []
        if p == "task":
            out.append({"ok": set(self.required_signals()) <= set(self.rec["signals"]), "text": "בחרתם את האותות להשוואה"})
            out.append({"ok": bool(self.rec["task_reason"]), "text": "כתבתם למה בחרתם אותם"})
        elif p == "baseline":
            out.append({"ok": bool(self.window_by_role("baseline")), "text": f"שמרתם מדידת בסיס בחלון יציב של {self.window_s:g} שניות"})
            out.append({"ok": bool(self.rec["predictions"]), "text": "כתבתם מה אתם מצפים שיקרה"})
        elif p == "change":
            out.append({"ok": bool(self.window_by_role("change")), "text": "שמרתם נקודת השוואה בחלון יציב אחרי השינוי"})
        elif p == "hypothesize":
            hs = self.current_hypotheses()
            need = int((self.ex.get("hypotheses") or {}).get("min_count", 2))
            out.append({"ok": len(hs) >= need, "text": f"לפחות {need} הסברים ({len(hs)})"})
            out.append({"ok": bool(hs) and all(h["expect"] for h in hs), "text": "לכל הסבר: מה הייתם מצפים למצוא"})
            out.append({"ok": bool(self.rec["hypotheses"]) and self.rec["hypotheses"][-1]["leading"] is not None, "text": "בחרתם הסבר מוביל"})
        elif p == "test":
            planned = bool(self.rec["plans"]) and not self.rec["plans"][-1]["confirmed"]
            out.append({"ok": planned or bool(self.rec["runs"]), "text": "הצעת בדיקה: פעולה אחת, תחזית וטווח"})
            out.append({"ok": bool(self.rec["runs"]) and self.rec["runs"][-1]["plan"] == len(self.rec["plans"]) - 1, "text": "אישרתם את הבדיקה"})
        elif p == "verify":
            v = self.rec["verdicts"][-1]["verdict"] if self.rec["verdicts"] else None
            out.append({"ok": v == "matches", "text": "מדידת אימות בחלון יציב שתואמת את התחזית"})
        elif p == "conclude":
            out.append({"ok": bool((self.rec.get("conclusion") or {}).get("ok")), "text": "מסקנה עם מספר ויחידה, ושתי שורות מהטבלה"})
            out.append({"ok": bool((self.rec.get("transfer") or {}).get("accepted")), "text": "ענית על שאלת ההעברה"})
        return out

    def _channels_view(self) -> list[dict]:
        out = []
        for r in self.selectable_roles():
            chs = []
            for c in self.station["roles"][r]:
                if c not in self.engine.source.channels():
                    continue
                m = measure.channel_meta(self.station, c)
                chs.append({"key": c, "name": m["name"], "unit": m["unit"], "kind": m.get("kind", "continuous"),
                            "instance": m.get("instance"), "source": m.get("source", "station"),
                            "decimals": measure.decimals(self.station, c)})
            out.append({"role": r, "name": self.role_name(r), "channels": chs,
                        "required": r in self.required_signals(), "suggested": r in self.suggested_signals()})
        return out

    def student_view(self, since: float = -1.0) -> dict:
        now = self.engine.now()
        shown_roles = self.rec["signals"] or []
        shown = [c for r in shown_roles for c in self.station.get("roles", {}).get(r, []) if c in self.engine.source.channels()]
        pts = self.engine.samples()
        series = {c: [[p.t, p.values.get(c), p.quality.get(c, "ok")] for p in pts if p.t > since + 1e-9] for c in shown}
        rows = [w for w in self.rec["windows"]] + [s for s in self.rec["snapshots"]]
        from ..measure import Snapshot, Window, ChannelStat
        objs = []
        for r in rows:
            if "t0" in r:
                objs.append(Window(r["t0"], r["t1"], {k: ChannelStat(**v) for k, v in r["channels"].items()}, r["stable"], r["reasons"], r["role"]))
            else:
                objs.append(Snapshot(r["t"], r["values"], r.get("label", "")))
        table_channels = [c for c in shown if measure.channel_meta(self.station, c).get("kind") == "continuous"]
        table = measure.table(self.station, objs, table_channels) if objs else []
        for row, obj in zip(table, rows):
            row["role"] = obj.get("role") or obj.get("label", "")
            row["label"] = self.row_label(row["role"])
        plan = self.rec["plans"][-1] if self.rec["plans"] else None
        phases = self.active_phases()
        return {
            "id": self.id, "kind": "flow", "label": self.label,
            "exercise": {"id": self.exercise_id, "title": self.ex["title"], "task": (self.ex.get("texts") or {}).get("task", ""),
                         "source": self.ex["source"]["kind"], "run": self.alias, "window_s": self.window_s},
            "station": {"title": self.station["title"]},
            "phases": [{"key": p, "title": self.phase_cfg(p).get("title", p),
                        "state": "done" if (self.rec["ended"] or phases.index(p) < phases.index(self.phase)) else "current" if p == self.phase else "todo"}
                       for p in phases],
            "phase": self.phase, "steps": self.step_types(), "ended": self.rec["ended"],
            "capture": self.step_config("capture") if "capture" in self.step_types() else None,
            "needs": self.needs(), "mentor": self.rec["mentor"],
            "now": round(now, 3), "holding": self.engine.holding,
            "hand": self.rec.get("hand"), "problem": self.rec.get("problem"), "paused": bool(self.rec.get("paused")),
            "hints": {"used": self.hints_used(), "left": max(0, min(self.hint_quota, len(self.archetype.get("hints") or [])) - self.hints_used()),
                      "wait": self.hint_wait()},
            "chat": self.rec.get("chat", [])[-3:],
            "scaffolds": {**self.scaffolds(), "data": self.scaffold_data()},
            "stable": measure.stable_now(self.station, pts, self.capture_channels(), now, self.window_s, self.change_times()) if self.rec["signals"] else None,
            "signals": {"available": self._channels_view(), "chosen": self.rec["signals"]},
            "series": series, "events": self.engine.events("student"),
            "records": {
                "table": table,
                "table_channels": [{"key": c, "name": measure.channel_meta(self.station, c)["name"],
                                    "unit": measure.channel_meta(self.station, c)["unit"]} for c in table_channels],
                "refused": [{"role": r["role"], "t0": r["t0"], "t1": r["t1"], "reasons": r["reasons"]} for r in self.rec["refused"][-3:]],
                "windows": [{"role": w["role"], "label": self.row_label(w["role"]), "t0": w["t0"], "t1": w["t1"]} for w in self.rec["windows"]],
                "predictions": self.rec["predictions"],
                "hypotheses": self.rec["hypotheses"][-1] if self.rec["hypotheses"] else None,
                "plan": None if not plan else {k: plan[k] for k in ("action", "changes", "hold", "prediction", "change_mind", "card", "confirmed")},
                "verdict": self.rec["verdicts"][-1] if self.rec["verdicts"] else None,
                "conclusion": self.rec["conclusion"], "transfer": self.rec["transfer"],
            },
            "actions": {"tests": tests_plan.actions_for(self.ex, self.station) if "plan_test" in self.step_types() else [],
                        "loops": (self.archetype.get("loops") or {}).get("not_yet", []) if self.phase == "verify" else [],
                        "transfer_question": (self.archetype.get("transfer") or {}).get("question", "")},
        }

    def teacher_view(self) -> dict:
        from . import teacher
        return teacher.detail(self)

    # ---------------------------------------------------------------- persistence
    def to_doc(self) -> dict:
        return {"kind": "flow", "id": self.id, "exercise_id": self.exercise_id, "label": self.label,
                "lesson_id": self.lesson_id, "token": self.token, "tenant_id": self.tenant_id, "members": self.members,
                "level": self.level, "simple": self.simple, "modules": self.modules, "created": self.created,
                "alias": self.alias, "phase": self.phase, "rec": self.rec, "engine": self.engine.state(),
                "hint_quota": self.hint_quota, "first_exercise": self.first_exercise, "scaffold_override": self.scaffold_override}

    @classmethod
    def from_doc(cls, d: dict, recordings: dict, clock: Callable[[], float] = time.time) -> "FlowSession":
        f = cls.__new__(cls)
        f.clock = clock
        for k in ("id", "exercise_id", "label", "lesson_id", "token", "tenant_id", "members", "level", "simple",
                  "modules", "created", "alias", "phase", "rec"):
            setattr(f, k, d.get(k))
        f._docs = {}
        f.hint_quota, f.first_exercise = d.get("hint_quota", 3), d.get("first_exercise", True)
        f.scaffold_override = d.get("scaffold_override") or {}
        f.ex = loader.exercise(f.exercise_id)
        f.archetype = loader.archetype(f.ex["archetype"])
        f.station = brains.station(f.ex["station"])
        f.window_s = float(f.archetype.get("window_s", 5))
        f._recordings = recordings
        f.engine = f._build_engine(d["engine"].get("speed", 1.0))
        f.engine.restore(d["engine"])
        return f


def brains_reasoning() -> dict:
    from ..reasoncheck import rules
    return rules()
