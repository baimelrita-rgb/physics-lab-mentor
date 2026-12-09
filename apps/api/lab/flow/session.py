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
from .. import ability_report, brains, measure, tests_plan, wellbeing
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
                 level: str = "", simple: bool = False, modules: dict | None = None,
                 docs: dict | None = None, hint_quota: int = 3, first_exercise: bool = True,
                 scaffold_override: dict | None = None):
        """docs: in-memory content {exercise, archetype?, scenario?, station?}, for a proposal of the
        generator and the simulated student; a session of a lesson always reads the content files."""
        self._docs = docs or {}
        self.hint_quota, self.first_exercise = hint_quota, first_exercise
        self.scaffold_override = dict(scaffold_override or {})
        self.id = uuid.uuid4().hex[:12]
        self.exercise_id, self.label, self.lesson_id = exercise_id, label, lesson_id
        self.clock, self.level, self.simple = clock, level, simple
        self.modules = _modules(modules, exercise_id, level)
        self.token, self.tenant_id, self.members = "", "default", []
        self.created = clock()
        self.ex = self._docs.get("exercise") or loader.exercise(exercise_id)
        self.archetype = self._docs.get("archetype") or loader.archetype(self.ex["archetype"])
        self.station = self._docs.get("station") or brains.station(self.ex["station"])
        self.window_s = float(self.archetype.get("window_s", 5))
        self.alias = f"הרצה {random.choice('אבגדהזחטכלמנסעפקרשת')}־{random.randint(1, 9)}"
        self.rec: dict = {"signals": [], "task_reason": "", "predictions": [], "windows": [], "snapshots": [],
                          "refused": [], "hypotheses": [], "plans": [], "runs": [], "verdicts": [],
                          "reveals": [], "references": [], "conclusion": None, "transfer": None, "transfer_tries": 0, "ended": None, "extension": None,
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
            source = RecordingSource(self.station, rec, branches=src.get("branches"), recordings=self._recordings)
        else:
            raise FlowError(["עמדה חיה עוד לא נתמכת בשלד"])
        return RunEngine(source, self.clock, speed)

    def phase_cfg(self, key: str) -> dict:
        base = dict(self.archetype["phases"].get(key) or {})
        base.update((self.ex.get("phases") or {}).get(key) or {})
        return base

    @property
    def hints(self) -> list[str]:
        """The exercise's own hints when it has them (its test differs from the archetype's usual one), else the archetype's."""
        return list(self.ex.get("hints") or self.archetype.get("hints") or [])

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
        t = {**(self.archetype.get("triggers") or {}).get(trigger or "", {}),
             **((self.ex.get("triggers") or {}).get(trigger or "") or {})}          # the exercise may word a trigger its own way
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
        values = {"window_s": f"{self.window_s:g}", **self._state_slots(), **{k: str(v) for k, v in slots.items()}}
        return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), raw)

    def _state_slots(self) -> dict:
        """{state}, {normal}: the station's first state channel and its normal value, in words (brain 2)."""
        for spec in (self.station.get("states") or {}).values():
            normal = spec["values"][0]
            return {"state": measure.channel_meta(self.station, spec["channel"])["name"],
                    "normal": (spec.get("labels") or {}).get(normal, normal)}
        return {}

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
        hold = self.phase_cfg(self.phase).get("clock", "run") == "hold" and \
            not (self.phase == "test" and self.rec.get("extra"))    # after the teacher's new scenario the group watches it
        if self.rec.get("ended") or self.rec.get("paused") or danger or hold or self.briefing_pending() \
                or self.station_pending():
            self.engine.hold()
        else:
            self.engine.resume()

    def _advance(self):
        """Move on while the advance rule of the current phase holds (evidence, not a button)."""
        while self.rec["ended"] is None and self.rec.get("revising") != self.phase \
                and holds(self.phase_cfg(self.phase).get("advance_when"), self):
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
              "hint": self.do_hint, "ask": self.do_ask, "recheck": self.do_recheck,
              "extension": self.do_extension, "safety_ack": self.do_safety_ack, "swap_roles": self.do_swap_roles,
              "station_ready": self.do_station_ready}.get(name)
        if fn is None:
            raise FlowError([f"פעולה לא מוכרת: {name}"])
        if self.briefing_pending() and name not in ("safety_ack", "hand", "problem"):
            raise FlowError(["קראו את תדריך הבטיחות ואשרו אותו לפני שמתחילים"])
        if self.station_pending() and name not in ("station_ready", "hand", "problem"):
            raise FlowError(["מחכים לאישור המורה על הכנת העמדה" if (self.rec.get("station") or {}).get("sent")
                             else "הכינו את העמדה ושלחו למורה לאישור לפני שמתחילים"])
        if name == "capture" and self.phase == "verify" and self.swap_pending():
            raise FlowError(["לפני מדידת האימות החליפו תפקידים: מי שתיעד/ה מפעיל/ה עכשיו את המסך"])
        self._action_said = None
        fn(data or {})
        if name not in ("loop", "hand", "problem", "hint", "ask", "safety_ack", "swap_roles", "station_ready"):
            self.rec["revising"] = None          # the group acted in the phase it went back to
        self._advance()
        self._action_said = None

    def unrecorded_roles(self) -> list[str]:
        """REQ-S-04: the station's signals that a recording does not have. They stay on the list, marked, so the
        group learns that the channel was not recorded instead of not seeing it at all."""
        if self.ex["source"]["kind"] != "recording":
            return []
        have = set(self.engine.source.channels())
        return [r for r, chs in self.station.get("roles", {}).items()
                if not any(c in have for c in chs)
                and any(measure.channel_meta(self.station, c).get("source") != "reference" for c in chs)]

    def unrecorded_text(self, role: str) -> str:
        """A command that was not logged is not the same as a value that did not change (REQ-E-02)."""
        chs = self.station.get("roles", {}).get(role, [])
        if chs and all(measure.channel_meta(self.station, c).get("source") == "command" for c in chs):
            return f"לא נרשמה הוראה: אין בהקלטה הזו רישום של ״{self.role_name(role)}״. זה לא אומר שהערך לא השתנה."
        return f"הערוץ לא הוקלט: אין בהקלטה הזו מדידה של ״{self.role_name(role)}״."

    def do_task(self, d: dict):
        self._require("choose_signals")
        gone = [r for r in d.get("signals", []) if r in self.unrecorded_roles()]
        if gone:
            self._log("task.unrecorded", signals=gone)
            raise FlowError([self.unrecorded_text(r) for r in gone] + ["בחרו אות אחר במקומו."])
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
        shape = None
        if self.step_config("predict").get("shape"):         # the shape of a relation, in the archetype's names
            shape = d.get("shape")
            if shape not in self.shape_names():
                raise FlowError(["בחרו איך לדעתכם ייראה הגרף"])
        self._scan(text)
        self.rec["predictions"].append({"text": text, "t_run": self.engine.now(), "phase": self.phase,
                                        **({"shape": shape} if shape else {})})
        self._log("predict", text=text, **({"shape": shape} if shape else {}))

    def runs_plan(self) -> dict | None:
        """The latest confirmed plan of a next run, while it is the current plan."""
        p = self.rec["plans"][-1] if self.rec["plans"] else None
        return p if p and p.get("runs") and p["confirmed"] else None

    def reference_names(self) -> dict:
        return dict((self.archetype.get("reference") or {}).get("names") or {})

    def direction_names(self) -> dict:
        return dict((self.archetype.get("directions") or {}).get("names") or {})

    def shape_names(self) -> dict:
        return dict((self.archetype.get("shapes") or {}).get("names") or {})

    def series_plan(self) -> dict | None:
        """The latest confirmed series plan, while it is the current plan."""
        p = self.rec["plans"][-1] if self.rec["plans"] else None
        return p if p and p.get("series") and p["confirmed"] else None

    def capture_channels(self) -> list[str]:
        """What a window measures: the chosen signals, the required ones, the roles the acceptance card
        checks, and the roles of the controls a test may change (their commanded value is checked too)."""
        control_roles = [a["role"] for a in tests_plan.actions_for(self.ex, self.station) if a.get("role")]
        roles = list(dict.fromkeys(self.rec["signals"] + self.required_signals() +
                                   list((self.ex.get("acceptance") or {}).get("hold", [])) +
                                   list(((self.ex.get("acceptance") or {}).get("tolerance") or {}).keys()) + control_roles +
                                   [r for p in self.rec["plans"][-1:] for r in p.get("hold", []) + [(p.get("prediction") or {}).get("role")] if r]))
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
            rp = self.runs_plan() if role == "run_b" else None
            if role == "run_b":
                if rp is None:
                    raise FlowError(["ההרצה הבאה עוד לא התחילה"])
                if t0 < self.rec["runs"][-1]["t_run"] - 1e-6:
                    w.reasons.append(f"החלון מתחיל לפני ש{rp['runs']['label']} התחילה")
                    w.stable = False
            sp = self.series_plan() if role == "series" else None
            if role == "series":
                if sp is None or sp["series"]["index"] >= len(sp["series"]["values"]):
                    raise FlowError(["אין ערך בסדרה שממתין למדידה"])
                if t0 < sp["series"]["applied_t"] - 1e-6:
                    w.reasons.append("החלון מתחיל לפני שהערך הנוכחי של הסדרה נקבע")
                    w.stable = False
            doc = {**w.to_dict(), "id": f"w{len(self.rec['windows']) + len(self.rec['refused']) + 1}", "by": "student"}
            if sp is not None:
                doc.update({"x": sp["series"]["values"][sp["series"]["index"]], "series_index": sp["series"]["index"],
                            "plan": len(self.rec["plans"]) - 1})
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
            if rp is not None:
                self._verify_runs(rp, doc)
            if sp is not None:
                self._series_next(sp)
        else:
            t = float(d.get("t", now))
            if t > now + 1e-6:
                raise FlowError(["אי אפשר לסמן רגע בעתיד של ההרצה"])
            chans = list(dict.fromkeys(self.capture_channels() + self.state_channels()))
            s = measure.snapshot(self.station, pts, chans, t, role)
            if s is None:
                raise FlowError(["אין עדיין נתונים בשנייה הזו"])
            reasons, trig = [], None
            off = self.off_states(s.t) if cfg.get("while_running") else []
            if off:
                reasons, trig = [f"ברגע שסימנתם {off[0]}"], "after_trip_only"
            elif "await_change" in self.step_types() and not self._differs({c: v["value"] for c, v in s.values.items()}):
                reasons, trig = ["עוד לא רואים שינוי לעומת מדידת הבסיס. המשיכו לעקוב"], "missing_info"
            doc = {**s.to_dict(), "role": role, "id": f"s{len(self.rec['snapshots']) + len(self.rec['refused']) + 1}"}
            if reasons:
                self.rec["refused"].append({**doc, "t0": s.t, "t1": s.t, "stable": False, "reasons": reasons, "trigger": trig})
                self._log("capture.refused", role=role, t=s.t, reasons=reasons, trigger=trig)
                self._say(trig) if trig == "after_trip_only" else self._say(None, reasons[0])
                raise FlowError(reasons, trig)
            self.rec["snapshots"].append(doc)
            self._log("capture.saved", role=role, t=s.t, origin="measurement")

    def _differs_from_baseline(self, w) -> bool:
        return self._differs({ch: stat.mean for ch, stat in w.channels.items()})

    def _differs(self, values: dict) -> bool:
        """A comparison point must show a change: a level or state that differs, or a value that moved more
        than twice its stable band (brain 2). Without a baseline there is nothing to compare."""
        base = self.window_by_role("baseline")
        if not base:
            return True
        for ch, v in values.items():
            if ch not in base["channels"]:
                continue
            b = (base["channels"].get(ch) or {}).get("mean")
            if v is None and b is not None:          # a reading that disappeared is a change the group sees
                return True
            if isinstance(v, str) or isinstance(b, str):
                if v != b:
                    return True
            elif isinstance(v, (int, float)) and isinstance(b, (int, float)):
                band = float(measure.sensor(self.station, ch).get("stable_band") or 0.0)
                if abs(v - b) > 2 * band:
                    return True
        return False

    # ---------------------------------------------------------------- moments, states, independent readings
    def state_channels(self) -> list[str]:
        have = set(self.engine.source.channels())
        return [sp["channel"] for sp in (self.station.get("states") or {}).values() if sp["channel"] in have]

    def station_value(self, channel: str, t: float):
        s = measure.snapshot(self.station, self.engine.samples(), [channel], t)
        return None if s is None else s.values[channel]["value"]

    def off_states(self, t: float) -> list[str]:
        """The states that were not in their normal value (the first one listed in brain 2) at t, in words."""
        out = []
        for sp in (self.station.get("states") or {}).values():
            if sp["channel"] not in self.engine.source.channels():
                continue
            v = self.station_value(sp["channel"], t)
            if v is not None and v != sp["values"][0]:
                lab = sp.get("labels") or {}
                out.append(f"{measure.channel_meta(self.station, sp['channel'])['name']} היה ״{lab.get(v, v)}״, "
                           f"ולא ״{lab.get(sp['values'][0], sp['values'][0])}״")
        return out

    def moments(self) -> list[dict]:
        """The moments the group saved: a row's second, or the end of a window."""
        out = [{"t": x["t"], "role": x.get("role") or x.get("label", ""), "id": x["id"]} for x in self.rec["snapshots"]]
        out += [{"t": w["t1"], "role": w["role"], "id": w["id"]} for w in self.rec["windows"]]
        for m in out:
            m["label"] = self.row_label(m["role"])
        return sorted(out, key=lambda m: m["t"])

    def row_at(self, t: float) -> dict | None:
        tol = float(getattr(self.engine.source, "dt", 1.0)) / 2 + 1e-6
        hits = [m for m in self.moments() if abs(m["t"] - t) <= tol]
        return min(hits, key=lambda m: abs(m["t"] - t)) if hits else None

    def reveal_times(self) -> int:
        return len({round(r["t"], 1) for r in self.rec.get("reveals", [])})

    def _target(self, plan: dict, t):
        """The saved moment of an independent check: an instrument channel, or the data record of a channel."""
        rv = plan["reveal"]
        if rv.get("record"):
            return tests_plan.record_target(self, plan["action"], rv["channel"], t)
        return tests_plan.reveal_target(self, plan["action"], rv["instance"], t)

    def _reveal(self, plan: dict, target: dict, center, text: str, recheck: bool = False, expect: str | None = None):
        """One independent reading at a saved moment, its verdict at once, and the record of both. From the data
        record, the reading is what the record says about the station's own reading (quality and age)."""
        record = plan["reveal"].get("record")
        if record:
            r = {"value": None}
        else:
            r = self.engine.reveal(target["channel"], target["t"])
            if r is None:
                raise FlowError(["אין עדיין קריאה מהמקור העצמאי ברגע הזה"])
        reading = {**{k: target[k] for k in ("instance", "channel", "station_channel", "name", "station_name", "row")},
                   "instrument": plan["action"].get("instrument"), "t": target["t"], "value": r["value"],
                   "station_value": target["station_value"] if record else self.station_value(target["station_channel"], target["t"]),
                   "unit": measure.channel_meta(self.station, target["channel"])["unit"], "prediction": text,
                   "center": center, "recheck": recheck, "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()}
        if record:
            reading.update({"record": record, "quality": target["quality"], "age": target["age"], "expect": expect})
        self.rec.setdefault("reveals", []).append(reading)
        self._log("reveal", origin="measurement", instance=reading["instance"], t=reading["t"], channel=reading["channel"],
                  value=reading["value"], station_value=reading["station_value"], recheck=recheck,
                  **({"record": record, "quality": target["quality"], "age": target["age"], "expect": expect} if record else {}))
        v = tests_plan.record_verdict(self, plan, reading, expect) if record else tests_plan.pair_verdict(self, plan, reading, center)
        self.rec["verdicts"].append({**v, "window": None, "reveal": len(self.rec["reveals"]) - 1, "immediate": True,
                                     "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
        self._log("verdict", origin="measurement", verdict=v["verdict"])
        if v["verdict"] == "matches":
            self._say("result_arrived")
        else:
            self._say(None, v["text"] + (". מה אומרת הרשומה על הקריאה שראיתם, ואיזה הסבר מתאים לזה? אפשר לבדוק שוב או לעדכן את ההשערה."
                                         if record else ". בדקו לפי הסדר: אותו ערוץ, אותו רגע, ואז הערך עצמו. אפשר לבדוק שוב או לעדכן את ההשערה."))
            self._action_said = self.rec["mentor"]["text"]       # stays when the reading moves the group to the next phase

    def do_recheck(self, d: dict):
        """The same independent source, another saved moment, a prediction written first (document 4)."""
        self._require("recheck")
        plan = next((p for p in reversed(self.rec["plans"]) if p.get("reveal") and p["confirmed"]), None)
        if plan is None:
            raise FlowError(["קודם בדיקה במקור העצמאי"])
        text = " ".join(str(d.get("text", "")).split())[:300]
        record = plan["reveal"].get("record")
        try:
            target = self._target(plan, d.get("t"))
        except tests_plan.PlanError as e:
            self._log("recheck.refused", trigger=e.trigger, reasons=e.reasons)
            self._say(e.trigger)
            raise FlowError(e.reasons, e.trigger)
        if any(abs(r["t"] - target["t"]) < 1.0 for r in self.rec["reveals"]):
            self._say(None, "את הרגע הזה כבר בדקתם. שמרו שורה ברגע אחר, כדי לראות אם הפער נשמר.")
            raise FlowError(["בחרו רגע אחר מזה שכבר בדקתם, כדי לראות אם הפער נשמר"])
        cats = tests_plan.record_doc(self, plan["action"]).get("categories", {}) if record else {}
        if not text or (record and d.get("expect") not in cats):
            raise FlowError(["לפני החשיפה: בחרו וכתבו מה תצפו לראות ברגע הזה"], "test_without_prediction")
        self._scan(text)
        if record:
            self._reveal(plan, target, None, text, recheck=True, expect=d["expect"])
        else:
            self._reveal(plan, target, tests_plan.reveal_center(self, target, plan["prediction"]), text, recheck=True)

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
        elif leading is not None and not self.rec.get("reveals") and \
                (brains.knowledge()["hypotheses"].get(items[leading]["code"] or "") or {}).get("needs_independent"):
            self._say("claims_name")            # a name for a fault, with no independent reading yet: a question, not a stop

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
        self._log("plan.saved", action=plan["action"]["ref"], changes=plan["changes"], reveal=plan.get("reveal"), series=(plan.get("series") or {}).get("values") and {"values": plan["series"]["values"]},
                  reference=plan.get("reference") and {k: plan["reference"][k] for k in ("doc", "role", "entry", "row")},
                  runs=plan.get("runs") and {"label": plan["runs"]["label"], "directions": plan["prediction"].get("directions")},
                  prediction=(plan["prediction"] or {}).get("text", ""))
        self._say(None, "קראו את כרטיס הקבלה. אם הוא מתאים למה שתכננתם, אשרו את הבדיקה. אפשר גם לערוך את ההצעה.")

    def do_confirm(self, d: dict):
        self._require("run_test")
        if not self.rec["plans"] or self.rec["plans"][-1]["confirmed"]:
            raise FlowError(["אין הצעת בדיקה שממתינה לאישור"], "test_without_prediction")
        plan = self.rec["plans"][-1]
        if self.rec.get("paused") or (self.rec.get("problem") or {}).get("kind") == "danger":
            raise FlowError(["המורה עצר/ה את הניסוי. הבדיקה תרוץ אחרי שהמורה ימשיך/תמשיך"])
        if plan.get("reveal"):               # an independent reading: at a moment already recorded, no run needed
            target = self._target(plan, plan["reveal"]["t"])
            plan["confirmed"] = True
            self.rec["runs"].append({"plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
            self._log("test.run", action=plan["action"]["ref"], changes={}, t_run=self.engine.now())
            self._reveal(plan, target, plan["prediction"].get("center"), plan["prediction"].get("text", ""),
                         expect=plan["prediction"].get("expect"))
            return
        if plan.get("reference"):            # a reference document: its value shows now, against the saved row
            plan["confirmed"] = True
            self.rec["runs"].append({"plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
            self._log("test.run", action=plan["action"]["ref"], changes={}, t_run=self.engine.now())
            self._compare_reference(plan)
            return
        self.engine.resume()                 # the test runs on the run clock
        t = self.engine.now()
        if plan.get("series"):               # a series: its first value now, the next ones as points are saved
            plan["series"]["index"] = 0
            self._apply_series(plan)
            plan["confirmed"] = True
            self.rec["runs"].append({"plan": len(self.rec["plans"]) - 1, "t_run": plan["series"]["applied_t"]})
            self._log("test.run", action=plan["action"]["ref"], changes=plan["changes"], t_run=plan["series"]["applied_t"])
            return
        if plan["changes"]:
            log = f"{plan['runs']['label']} התחילה" if plan.get("runs") else f"בקשת התלמידים אושרה · {plan['action']['label']}"
            try:
                t = self.engine.apply(plan["changes"], by="exercise" if plan.get("runs") else "student", log=log)
            except ActionError as e:
                raise FlowError(e.reasons, "two_variables")
        plan["confirmed"] = True
        self.rec["runs"].append({"plan": len(self.rec["plans"]) - 1, "t_run": t})
        self._log("test.run", action=plan["action"]["ref"], changes=plan["changes"], t_run=t)

    def _apply_series(self, plan: dict):
        s = plan["series"]
        v = s["values"][s["index"]]
        try:
            s["applied_t"] = self.engine.apply({s["control"]: v}, by="student",
                                               log=f"סדרה · נקודה {s['index'] + 1} מתוך {len(s['values'])}: {tests_plan.LTR}{v:g} {plan['action'].get('unit', '')}".rstrip() + tests_plan.PDI)
        except ActionError as e:
            raise FlowError(e.reasons, "two_variables")
        self._log("series.value", index=s["index"], value=v, t_run=s["applied_t"])

    def _series_next(self, plan: dict):
        """After a point is saved: set the next value, or judge the whole series."""
        s = plan["series"]
        s["index"] += 1
        if s["index"] < len(s["values"]):
            self._apply_series(plan)
            self._say(None, f"נשמרה נקודה {s['index']} מתוך {len(s['values'])}. הערך הבא נקבע: {tests_plan.LTR}"
                            f"{s['values'][s['index']]:g} {plan['action'].get('unit', '')}".rstrip() + f"{tests_plan.PDI}. חכו לחלון יציב ושמרו.")
            return
        v = tests_plan.series_verdict(self, plan)
        self.rec["verdicts"].append({**v, "window": None, "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
        self._log("verdict", origin="measurement", verdict=v["verdict"], shape=v.get("shape"))
        if v["verdict"] == "matches":
            self._say("result_arrived")
        elif v["verdict"] == "not_yet":
            self._say(None, v["text"] + ". זה ממצא, לא טעות: במסקנה כתבו מה הנקודות מראות, ובמה זה שונה ממה שחזיתם.")
        else:
            self._say(None, v["text"] + ". אפשר לתכנן סדרה חדשה.")
        if v["verdict"] != "invalid":
            self._action_said = self.rec["mentor"]["text"]

    def _compare_reference(self, plan: dict):
        """The entry's value, the ratio and its verdict at once (A-REFERENCE)."""
        v = tests_plan.reference_verdict(self, plan)
        r = plan["reference"]
        self.rec["references"].append({**{k: v[k] for k in ("role", "entry", "value", "unit", "measured", "ratio", "category")},
                                       "row": r["row"], "channel": r["channel"], "doc": r["doc"],
                                       "expect": plan["prediction"]["expect"], "plan": len(self.rec["plans"]) - 1,
                                       "t_run": self.engine.now()})
        self._log("reference", origin="measurement", role=v["role"], entry=v["entry"], value=v["value"], measured=v["measured"],
                  ratio=round(v["ratio"], 4), category=v["category"], expect=plan["prediction"]["expect"])
        self.rec["verdicts"].append({**v, "window": None, "immediate": True, "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
        self._log("verdict", origin="measurement", verdict=v["verdict"], kind="reference")
        need = int((self.archetype.get("reference") or {}).get("min_roles", 1))
        done = len({x["role"] for x in self.rec["references"]})
        if v["verdict"] == "matches":
            self._say("result_arrived")
        else:
            self._say(None, v["text"] + ". זה ממצא, לא טעות: במסקנה כתבו מה המדידה הראתה ובמה זה שונה ממה שציפיתם.")
        if done < need:
            self._action_said = None
            left = need - done
            self.rec["mentor"]["text"] += " עכשיו השוו גודל נוסף ללוחית." if left == 1 else f" השוו עוד {left} גדלים שונים ללוחית."
        else:
            self._action_said = self.rec["mentor"]["text"]

    def _verify_runs(self, plan: dict, window: dict):
        v = tests_plan.runs_verdict(self, plan, window)
        self.rec["verdicts"].append({**v, "window": window["id"], "plan": len(self.rec["plans"]) - 1, "t_run": self.engine.now()})
        self._log("verdict", origin="measurement", verdict=v["verdict"], kind="runs")
        if v["verdict"] == "matches":
            self._say("result_arrived")
        elif v["verdict"] == "not_yet":
            self._say(None, v["text"] + ". זה ממצא, לא טעות: במסקנה כתבו מה השתנה בפועל, ובמה זה שונה ממה שחזיתם.")
        else:
            self._say(None, v["text"] + ". שמרו חלון יציב חדש בהרצה הזו.")
        if v["verdict"] != "invalid":
            self._action_said = self.rec["mentor"]["text"]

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
        if to != "verify" and self.rec["runs"]:
            self.rec["runs"][-1]["looped"] = True
        if to != "verify":
            # back to revise: the phase stays until the group acts in it, even if what it saved before
            # still meets the phase's rule (otherwise "back to the hypotheses" would skip right past them)
            self.rec["revising"] = to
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
        labels = {w["role"] for w in self.rec["windows"]} | {s.get("role") or s.get("label") for s in self.rec["snapshots"]} | \
            ({"reveal"} if self.rec.get("reveals") else set()) | ({"reference"} if self.rec.get("references") else set())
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
        over = [w for w in ((self.archetype.get("scope") or {}).get("overclaim") or []) if w in text]
        if over:
            self.rec["conclusion"]["overclaim"] = over
            if not self.rec.get("overclaim_asked"):   # one question about the scope; the next version is accepted
                self.rec["overclaim_asked"] = True
                self.rec["conclusion"]["ok"] = False
                self._log("conclusion.overclaim", words=over)
                self._say("overclaim")
                raise FlowError([self.rec["mentor"]["text"]], "overclaim")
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
        accepted = good                       # always a reasoned answer (product decision, Dec 2026; REQ-C-02)
        self.rec["transfer"] = {"text": text, "concepts": hits, "good": good, "accepted": accepted}
        self._log("transfer", text=text, concepts=hits, good=good)
        if not accepted:
            again = "הסבירו בעוד משפט איך הייתם בודקים: מה משנים ומה משאירים קבוע?"
            if self.rec["transfer_tries"] >= 2:                   # the teacher's card shows it from now on
                again += " אם נתקעתם, אפשר לבקש את המורה."
            raise FlowError([again])

    def do_end_open(self, d: dict):
        missing = " ".join(str(d.get("missing", "")).split())[:300]
        if not missing:
            raise FlowError(["כתבו מה חסר: איזו מדידה או קריאה הייתה מאפשרת להכריע"], "missing_info")
        self._scan(missing)
        self.rec["ended"] = "open"
        self.rec["open_missing"] = missing
        self.engine.hold()
        self._log("flow.ended_open", missing=missing)

    def extension_view(self) -> dict | None:
        """Plan L10: the numeric question after the exercise, for a group that ended. The answer stays in the key;
        the screen gets only whether the group's number was right."""
        spec = self.ex.get("extension") if self.rec["ended"] else None
        if not spec:
            return None
        return {"question": spec["question"], "unit": spec.get("unit", ""), "answered": self.rec.get("extension")}

    def do_extension(self, d: dict):
        import math
        if not self.rec["ended"] or not self.ex.get("extension"):
            raise FlowError(["אין שאלת הרחבה בשלב הזה"])
        try:
            value = float(str(d.get("value", "")).replace(",", "."))
        except ValueError:
            value = float("nan")
        if not math.isfinite(value):
            raise FlowError(["כתבו מספר"])
        prev = self.rec.get("extension") or {}
        if prev.get("correct"):
            return                                                  # a right answer is not overwritten
        tries = prev.get("tries", 0)
        if tries >= 3:
            raise FlowError(["נגמרו הניסיונות לשאלה הזאת"])
        k = (self.ex.get("key") or {}).get("extension") or {}
        ok = abs(value - float(k["answer"])) <= float(k.get("tolerance", 0))
        self.rec["extension"] = {"value": value, "correct": ok, "tries": tries + 1, "left": 2 - tries}
        self._log("extension", value=value, correct=ok)

    def do_hand(self, d: dict):
        """'We need the teacher' (any phase). The teacher screen shows it until the teacher answers."""
        raised = bool(d.get("raised", True))
        if raised and not self.module("hand"):
            raise FlowError(["בשיעור הזה פונים למורה ישירות, בלי הטאבלט"])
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

    def module(self, key: str) -> bool:
        """Whether the lesson has a module on (docs/21 section 15; content/modules.yaml)."""
        return bool(self.modules.get(key, True))

    def hint_wait(self) -> int:
        if not self.module("hint_gap"):
            return 0
        last = max((e["at"] for e in self.rec["log"] if e["type"] == "hint"), default=None)
        return 0 if last is None else max(0, int(self.HINT_GAP_S - (self.clock() - last)))

    def do_hint(self, d: dict):
        """The archetype's hints, in order (docs/21, section 10.2): the quota and the 45 s gap of round 3."""
        hints = list(self.hints)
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
        if not self.module("free_question"):
            raise FlowError(["בשיעור הזה אין שאלה פתוחה למנטור. אפשר לבקש רמז או לקרוא למורה"])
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
            r = dictionary.reply(text, self._dict_state(), leaks, self.level)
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
        if p == "verify" and self.roles() is not None:
            out.append({"ok": self.swapped_for_verify(), "text": "החלפתם תפקידים לפני מדידת האימות"})
        if p == "task":
            out.append({"ok": set(self.required_signals()) <= set(self.rec["signals"]), "text": "בחרתם את האותות להשוואה"})
            out.append({"ok": bool(self.rec["task_reason"]), "text": "כתבתם למה בחרתם אותם"})
        elif p == "baseline":
            out.append({"ok": bool(self.window_by_role("baseline")), "text": f"שמרתם מדידת בסיס בחלון יציב של {self.window_s:g} שניות"})
            out.append({"ok": bool(self.rec["predictions"]), "text": "כתבתם מה אתם מצפים שיקרה"})
        elif p == "change":
            if self.step_config("capture").get("kind") == "snapshot":
                out.append({"ok": any(x.get("role") == "change" for x in self.rec["snapshots"]),
                            "text": f"שמרתם שורה: {self.row_label('change')}" + (f", כש{self._state_slots()['state']} ״{self._state_slots()['normal']}״"
                                                                               if self.step_config("capture").get("while_running") and self._state_slots() else "")})
            else:
                out.append({"ok": bool(self.window_by_role("change")), "text": "שמרתם נקודת השוואה בחלון יציב אחרי השינוי"})
        elif p == "hypothesize":
            hs = self.current_hypotheses()
            need = int((self.ex.get("hypotheses") or {}).get("min_count", 2))
            out.append({"ok": len(hs) >= need, "text": f"לפחות {need} הסברים ({len(hs)})"})
            out.append({"ok": bool(hs) and all(h["expect"] for h in hs), "text": "לכל הסבר: מה הייתם מצפים למצוא"})
            out.append({"ok": bool(self.rec["hypotheses"]) and self.rec["hypotheses"][-1]["leading"] is not None, "text": "בחרתם הסבר מוביל"})
        elif p == "test" and self.reference_names():
            need = int((self.archetype.get("reference") or {}).get("min_roles", 1))
            done = {x["role"]: x for x in self.rec["references"]}
            for i in range(max(need, len(done))):
                r = list(done.values())[i] if i < len(done) else None
                out.append({"ok": r is not None, "text": f"השוואה {i + 1} ללוחית" +
                            (f": {self.role_name(r['role'])}, {r['ratio'] * 100:.0f}% מהערך הנקוב" if r else ": גודל, שורה מהלוחית ותחזית")})
        elif p == "test":
            planned = bool(self.rec["plans"]) and not self.rec["plans"][-1]["confirmed"]
            runs = self.rec["runs"]                   # a run that a loop or a new scenario closed does not count
            ran = bool(runs) and runs[-1]["plan"] == len(self.rec["plans"]) - 1 and not runs[-1].get("looped")
            out.append({"ok": planned or ran, "text": "הצעת בדיקה: פעולה אחת, תחזית וטווח"})
            acts = tests_plan.actions_for(self.ex, self.station)
            if any(a.get("record") for a in acts):
                out[-1]["text"] = "הצעת בדיקה: ערוץ, רגע ששמרתם, ומה תראה הרשומה לפני החשיפה"
            elif "reveal_source" in [a["type"] for a in acts]:
                out[-1]["text"] = "הצעת בדיקה: אותו ערוץ ואותו רגע, ותחזית לפני החשיפה"
            out.append({"ok": ran, "text": "אישרתם את הבדיקה"})
        elif p == "verify":
            v = self.rec["verdicts"][-1]["verdict"] if self.rec["verdicts"] else None
            reveal = bool(self.rec.get("reveals"))
            rp = self.runs_plan()
            if rp:
                out.append({"ok": bool(self.window_by_role("run_b")), "text": f"חלון יציב ב{rp['runs']['label']}"})
                return out
            sp = self.series_plan()
            if sp:
                s, unit = sp["series"], sp["action"].get("unit", "")
                for i, x in enumerate(s["values"]):
                    out.append({"ok": i < s["index"], "text": f"נקודה {i + 1}: {tests_plan.LTR}{x:g} {unit}".rstrip() + tests_plan.PDI +
                                (" · עכשיו" if i == s["index"] else "")})
                return out
            record = reveal and self.rec["reveals"][0].get("record")
            out.append({"ok": v == "matches", "text": "רשומה שתואמת את התחזית" if record else
                        "קריאה עצמאית שתואמת את התחזית" if reveal else "מדידת אימות בחלון יציב שתואמת את התחזית"})
            if "recheck" in self.step_types():
                out.append({"ok": self.reveal_times() >= 2, "text": "בדיקה חוזרת ברשומה, ברגע אחר" if record else "בדיקה חוזרת במקור העצמאי, ברגע אחר"})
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
                            "decimals": measure.decimals(self.station, c), "labels": self._value_labels(c)})
            out.append({"role": r, "name": self.role_name(r), "channels": chs,
                        "required": r in self.required_signals(), "suggested": r in self.suggested_signals()})
        for r in self.unrecorded_roles():
            out.append({"role": r, "name": self.role_name(r), "channels": [], "required": r in self.required_signals(), "suggested": False,
                        "unrecorded": self.unrecorded_text(r)})
        return out

    def _value_labels(self, channel: str) -> dict:
        return measure.value_labels(self.station, channel)

    def _reveals_view(self) -> list[dict]:
        out = []
        for r in self.rec.get("reveals", []):
            if r.get("record"):
                action = {"record": r["record"]}
                out.append({"name": tests_plan.record_doc(self, action).get("name", ""), "station_name": r["station_name"], "t": r["t"],
                            "instance": r["instance"], "record": True,
                            "categories": [{"id": k, "name": v} for k, v in tests_plan.record_doc(self, action).get("categories", {}).items()],
                            "text": tests_plan.record_text(self, action, r["quality"], r["age"]),
                            "station_text": measure.fmt(self.station, r["channel"], r["station_value"]) if isinstance(r["station_value"], (int, float)) else "אין ערך",
                            "prediction": r.get("prediction", ""), "recheck": r.get("recheck", False)})
                continue
            out.append({"name": r["name"], "station_name": r["station_name"], "t": r["t"], "instance": r["instance"],
                        "text": measure.fmt(self.station, r["channel"], r["value"]),
                        "station_text": measure.fmt(self.station, r["station_channel"], r["station_value"]),
                        "prediction": r.get("prediction", ""), "recheck": r.get("recheck", False)})
        return out

    def _references_view(self) -> list[dict]:
        out, names = [], self.reference_names()
        for r in self.rec.get("references", []):
            e = tests_plan.reference_entry(self.station, r["doc"], r["entry"]) or {}
            out.append({"role": r["role"], "name": self.role_name(r["role"]), "entry": e.get("name", r["entry"]),
                        "doc": e.get("doc_name", r["doc"]), "row": self.row_label(r["row"]),
                        "measured": measure.fmt(self.station, r["channel"], r["measured"]),
                        "value": measure.fmt(self.station, r["channel"], r["value"]), "percent": round(r["ratio"] * 100),
                        "category": names.get(r["category"], r["category"]), "expect": names.get(r["expect"], r["expect"]),
                        "matches": r["category"] == r["expect"]})
        return out

    def _series_view(self) -> dict | None:
        """The X–Y view of a series (docs/22): the points saved so far, the predicted shape, and the fitted
        line only once the whole series is judged."""
        plan = next((p for p in reversed(self.rec["plans"]) if p.get("series")), None)
        if plan is None or not plan["confirmed"]:
            return None
        s, st = plan["series"], self.station
        pts = tests_plan.series_points(self, plan)
        done = s["index"] >= len(s["values"])
        cm, mm = measure.channel_meta(st, s["channel"]) if s["channel"] else {}, measure.channel_meta(st, s["measure"])
        predicted = next((p.get("shape") for p in reversed(self.rec["predictions"]) if p.get("shape")), None)
        f = tests_plan.fit(pts) if done else None
        return {"x": {"name": cm.get("name", s["control"]), "unit": plan["action"].get("unit", "")},
                "y": {"name": mm["name"], "unit": mm["unit"], "decimals": measure.decimals(st, s["measure"])},
                "values": s["values"], "index": s["index"], "done": done,
                "points": [{"x": p["x"], "y": p["y"], "role": p["role"], "text": measure.fmt(st, s["measure"], p["y"])} for p in pts],
                "predicted": predicted, "shape_names": self.shape_names(),
                "fit": None if not f else {"slope": f["slope"], "intercept": f["intercept"]}}

    def student_view(self, since: float = -1.0) -> dict:
        now = self.engine.now()
        shown_roles = self.rec["signals"] or []
        shown = [c for r in shown_roles for c in self.station.get("roles", {}).get(r, []) if c in self.engine.source.channels()]
        pts = self.engine.samples()
        series = {c: [[p.t, p.values.get(c), p.quality.get(c, "ok")] for p in pts if p.t > since + 1e-9] for c in shown}
        rows = sorted(self.rec["windows"] + self.rec["snapshots"], key=lambda r: r.get("t0", r.get("t", 0.0)))
        from ..measure import Snapshot, Window, ChannelStat
        objs = []
        for r in rows:
            if "t0" in r:
                objs.append(Window(r["t0"], r["t1"], {k: ChannelStat(**v) for k, v in r["channels"].items()}, r["stable"], r["reasons"], r["role"]))
            else:
                objs.append(Snapshot(r["t"], r["values"], r.get("role") or r.get("label", "")))
        table_channels = [c for c in shown if measure.channel_meta(self.station, c).get("kind") == "continuous"]
        table = measure.table(self.station, objs, table_channels) if objs else []
        for row, obj in zip(table, rows):
            row["role"] = obj.get("role") or obj.get("label", "")
            row["label"] = self.row_label(row["role"])
            if obj.get("x") is not None:
                row["label"] += f" · {obj['x']:g}"
        plan = self.rec["plans"][-1] if self.rec["plans"] else None
        phases = self.active_phases()
        return {
            "id": self.id, "kind": "flow", "label": self.label,
            "exercise": {"id": self.exercise_id, "title": self.ex["title"], "task": (self.ex.get("texts") or {}).get("task", ""),
                         "source": self.ex["source"]["kind"], "run": self.alias, "window_s": self.window_s,
                         "dt": float(getattr(self.engine.source, "dt", 1.0))},
            "station": {"title": self.station["title"]},
            "phases": [{"key": p, "title": self.phase_cfg(p).get("title", p),
                        "state": "done" if (self.rec["ended"] or phases.index(p) < phases.index(self.phase)) else "current" if p == self.phase else "todo"}
                       for p in phases],
            "phase": self.phase, "steps": self.step_types(), "ended": self.rec["ended"],
            "summary": ability_report.personal(self),         # docs/23, stage 10: the personal summary at the end
            "extension": self.extension_view(),
            "capture": self.step_config("capture") if "capture" in self.step_types() else None,
            "needs": self.needs(),
            "mentor": self.rec["mentor"] if self.module("ai_why") or not self.rec["mentor"] else {**self.rec["mentor"], "why": ""},
            "briefing": self.briefing() if self.briefing_pending() else None, "simple": bool(self.simple),
            "station_setup": ({"items": self.station_readings(), "sent": bool((self.rec.get("station") or {}).get("sent")),
                               "returned": (self.rec.get("station") or {}).get("returned")}
                              if not self.briefing_pending() and self.station_pending() else None),
            "roles": ({**self.roles(), "swaps": len(self.rec.get("role_swaps") or []),
                       "swap_due": self.phase == "verify" and self.swap_pending()} if self.roles() else None),
            "merged_into": (self.rec.get("merged_into") or {}).get("label"),
            "modules": {k: self.module(k) for k in ("read_aloud", "large_text", "ai_why", "free_question", "hand", "glossary")},
            # docs/20: the terms taught at the lesson's level, in its words (the tablet marks them)
            "glossary": [{"term": g["term"], "def": g["def"]} for g in brains.glossary_for(self.level) if g["taught"]]
            if self.module("glossary") else [],
            "now": round(now, 3), "holding": self.engine.holding,
            "hand": self.rec.get("hand"), "problem": self.rec.get("problem"), "paused": bool(self.rec.get("paused")),
            "hints": {"used": self.hints_used(), "left": max(0, min(self.hint_quota, len(self.hints)) - self.hints_used()),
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
                "moments": [{"t": m["t"], "role": m["role"], "label": m["label"]} for m in self.moments()],
                "reveals": self._reveals_view(),
                "series": self._series_view(),
                "references": self._references_view(),
                "predictions": self.rec["predictions"],
                "hypotheses": self.rec["hypotheses"][-1] if self.rec["hypotheses"] else None,
                "plan": None if not plan else {k: plan.get(k) for k in ("action", "changes", "hold", "prediction", "change_mind", "card", "confirmed", "reveal", "series", "runs", "reference")},
                "verdict": self.rec["verdicts"][-1] if self.rec["verdicts"] else None,
                "conclusion": self.rec["conclusion"], "transfer": self.rec["transfer"],
            },
            "shapes": self.shape_names() if self.step_config("predict").get("shape") else None,
            "reference_names": self.reference_names() or None,
            "directions": self.direction_names() or None,
            "actions": {"tests": tests_plan.actions_for(self.ex, self.station) if "plan_test" in self.step_types() else [],
                        "loops": (self.archetype.get("loops") or {}).get("not_yet", []) if self.phase == "verify" else [],
                        "transfer_question": (self.archetype.get("transfer") or {}).get("question", "")},
        }

    # ---------------------------------------------------------------- roles in a pair (REQ-W-01)
    def roles(self) -> dict | None:
        """Operator and recorder, when the group has two or more members and the lesson keeps the module on.
        Ids of the members only; the app adds the names from the roster (names stay out of the record)."""
        if not self.module("pair_roles") or len(self.members) < 2:
            return None
        r = self.rec.get("roles") or {}
        if r.get("operator") not in self.members or r.get("recorder") not in self.members or r["operator"] == r["recorder"]:
            r = {"operator": self.members[0], "recorder": self.members[1]}
            self.rec["roles"] = r
        return r

    def swapped_for_verify(self) -> bool:
        """A swap after the first test plan (in the test or the verify phase) counts as the swap before verifying."""
        return any(x.get("plan", -1) >= 0 and x.get("phase") in ("test", "verify") for x in self.rec.get("role_swaps") or [])

    def swap_pending(self) -> bool:
        return self.roles() is not None and not self.swapped_for_verify() and not self.rec.get("ended")

    def do_swap_roles(self, d: dict):
        r = self.roles()
        if r is None:
            raise FlowError(["בקבוצה הזו אין תפקידים להחלפה"])
        self.rec["roles"] = {"operator": r["recorder"], "recorder": r["operator"]}
        self.rec.setdefault("role_swaps", []).append({"at": self.clock(), "t_run": round(self.engine.now(), 3),
                                                      "phase": self.phase, "plan": len(self.rec["plans"]) - 1})
        self._log("roles.swap", text="הקבוצה החליפה תפקידים")

    # ---------------------------------------------------------------- safety briefing before the exercise
    def briefing(self) -> list[dict]:
        """The station's briefing (brain 2, safety.briefing), when the lesson turned it on."""
        if not self.module("safety_briefing"):
            return []
        return list(((self.station.get("safety") or {}).get("briefing")) or [])

    def briefing_pending(self) -> bool:
        return bool(self.briefing()) and not self.rec.get("safety_ack") and not self.rec.get("ended")

    def do_safety_ack(self, d: dict):
        if not self.briefing():
            raise FlowError(["בשיעור הזה אין תדריך בטיחות"])
        self.rec["safety_ack"] = self.clock()
        self._log("safety.ack", text="הקבוצה אישרה את תדריך הבטיחות")
        self.sync_clock()

    # ---------------------------------------------------------------- the group sets the station up, the teacher approves
    def station_items(self) -> list[dict]:
        """What the group sets and reads on the station before the run (brain 2, station_check), with the expected
        value from the run's starting point (or `value` in the station file). Only when the lesson turned it on."""
        if not self.module("station_check"):
            return []
        items = self.station.get("station_check") or []
        if not items:
            return []
        start = (self.rec.get("station") or {}).get("start")
        if start is None:
            pts = self.engine.source.samples(0.0, 0.0)
            start = {k: v for k, v in (pts[0].values if pts else {}).items() if isinstance(v, (int, float))}
            self.rec.setdefault("station", {})["start"] = start
        out = []
        for it in items:
            ch = it["channel"]
            exp = it.get("value", start.get(ch))
            if not isinstance(exp, (int, float)):
                continue
            meta = measure.channel_meta(self.station, ch)
            dec = int(meta.get("decimals", 2))
            out.append({"id": ch, "display": it.get("display", ""), "name": meta.get("name", ch), "unit": meta.get("unit", ""),
                        "expected": round(float(exp), dec), "tolerance": float(it.get("tolerance", 0)),
                        "approx": bool(it.get("approx")), "what": it.get("what", ""), "info": it.get("info", "")})
        return out

    def station_pending(self) -> bool:
        return bool(self.station_items()) and not (self.rec.get("station") or {}).get("approved") and not self.rec.get("ended")

    def station_readings(self) -> list[dict]:
        got = (self.rec.get("station") or {}).get("readings") or {}
        out = []
        for it in self.station_items():
            v = got.get(it["id"])
            out.append({**it, "value": v, "match": v is not None and abs(v - it["expected"]) <= it["tolerance"] + 1e-9})
        return out

    def do_station_ready(self, d: dict):
        items = self.station_items()
        if not items:
            raise FlowError(["בשיעור הזה אין הכנת עמדה"])
        st = self.rec.setdefault("station", {})
        if st.get("approved"):
            raise FlowError(["המורה כבר אישר/ה את העמדה"])
        raw, readings, missing = d.get("readings") or {}, {}, []
        for it in items:
            try:
                readings[it["id"]] = float(str(raw.get(it["id"], "")).replace(",", "."))
            except ValueError:
                missing.append(it["display"] or it["name"])
        if missing:
            raise FlowError([f"כתבו מה מראה {m}" for m in missing])
        st.update(readings=readings, sent=self.clock(), returned=None)
        n = sum(1 for r in self.station_readings() if r["match"])
        self._log("station.sent", text=f"הקבוצה הכינה את העמדה ושלחה לאישור ({n} מתוך {len(items)} תואמים)")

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
        f.modules = _modules(f.modules, f.exercise_id, f.level)
        f.ex = loader.exercise(f.exercise_id)
        f.archetype = loader.archetype(f.ex["archetype"])
        f.station = brains.station(f.ex["station"])
        f.window_s = float(f.archetype.get("window_s", 5))
        f._recordings = recordings
        f.engine = f._build_engine(d["engine"].get("speed", 1.0))
        f.engine.restore(d["engine"])
        return f


def _modules(given, exercise_id: str, level: str) -> dict:
    """A lesson's modules as a dict; a session without a lesson (or saved before modules) has the defaults."""
    from .. import modules
    if isinstance(given, dict) and given:
        return {**modules.resolve({}, exercise_id, level), **given}
    return modules.resolve({k: True for k in given or []}, exercise_id, level)


def brains_reasoning() -> dict:
    from ..reasoncheck import rules
    return rules()
