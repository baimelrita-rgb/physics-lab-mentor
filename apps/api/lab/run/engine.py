"""The run engine (docs/21, section 4; docs/23, stage 2).

One clock per run, one source behind it. Everything above the engine sees only what has happened up to
the clock (the time gate), never a scenario parameter, a future event or an instrument reading that was
not revealed. Actions are checked against the station's controls and the safety envelope before they run.
"""
from __future__ import annotations

from typing import Callable

from .. import envelope
from .model import ModelError
from .sources import Change


class ActionError(ValueError):
    """An action the run refuses, with the reasons (Hebrew, for the student and the teacher)."""

    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class RunEngine:
    def __init__(self, source, clock: Callable[[], float], speed: float = 1.0):
        self.source, self.clock, self.speed = source, clock, float(speed)
        self.t_start = clock()
        self.marks: dict[str, float] = {}
        self.actions: list[dict] = []        # what was applied, by whom, when (replay = seed + this list)

    # ---------------------------------------------------------------- time gate
    def now(self) -> float:
        t = (self.clock() - self.t_start) * self.speed
        return max(0.0, min(t, self.source.duration))

    def samples(self, since: float = -1.0):
        """Points after `since` and up to now. Reference instruments are not in them."""
        t1 = self.now()
        return [p for p in self.source.samples(0.0, t1) if p.t > since + 1e-9]

    def events(self, audience: str = "student") -> list[dict]:
        out = []
        for c in self.source.events(0.0, self.now()):
            if c.log and (audience == "teacher" or c.visible_to == "student"):
                out.append({"t": c.t, "text": c.log, "origin": c.origin, "kind": c.kind if c.origin != "student" else "action"})
        return out

    # ---------------------------------------------------------------- scripted events
    def _scenario_events(self) -> list[dict]:
        return list(getattr(self.source, "sc", {}).get("events", []))

    def mark(self, name: str):
        """A moment of the flow (baseline_saved, …). Events that wait for it are scheduled now."""
        if name in self.marks:
            return
        t = self.now()
        self.marks[name] = t
        for ev in self._scenario_events():
            if ev["when"].get("after") == name:
                self.source.schedule_event(ev, t + float(ev["when"].get("delay_s", 0.0)), origin="scenario")

    def trigger(self, event_id: str):
        """A scripted event the teacher starts from the teacher screen."""
        ev = next((e for e in self._scenario_events() if e["id"] == event_id and e["when"].get("teacher_trigger")), None)
        if ev is None:
            raise ActionError([f"אין אירוע מורה בשם {event_id}"])
        self.source.schedule_event(ev, self.now(), origin="teacher")

    def teacher_events(self) -> list[dict]:
        return [{"id": e["id"], "log": e.get("log", "")} for e in self._scenario_events() if e["when"].get("teacher_trigger")]

    # ---------------------------------------------------------------- actions
    def check(self, changes: dict) -> list[str]:
        """Reasons an action may not run: unknown control, a value outside its range or levels, or a
        steady state outside the safety envelope (one envelope for everything, docs/02)."""
        model = getattr(self.source, "model", None)
        if model is None:
            return ["אי אפשר לשנות בקרה בהקלטה בלי ענף מוקלט"]
        reasons = []
        spec = model.controls_spec
        for k, v in changes.items():
            c = spec.get(k)
            name = (c or {}).get("label", k)
            if c is None:
                reasons.append(f"{k} אינו בקרה של העמדה")
            elif c.get("kind") == "level":
                if v not in c.get("values", []):
                    reasons.append(f"ל{name} אין רמה {v}")
            else:
                lo, hi = (c.get("range") or [None, None])
                if not isinstance(v, (int, float)) or (lo is not None and v < lo) or (hi is not None and v > hi):
                    reasons.append(f"הערך {v} מחוץ לתחום של {name} ({lo}–{hi} {c.get('unit', '')})".rstrip())
        if reasons:
            return reasons
        try:
            op = model.operating_point({**model.controls, **changes})
        except ModelError:
            return ["אין לעמדה נקודת עבודה לשינוי הזה"]
        values = {c: op[r] for r in op for c in model.role_channels[r]}
        for rule in envelope.rules():
            tol = float(rule.get("tolerance", 0.0))
            for ch in rule.get("channels", []):
                v = values.get(ch)
                if not isinstance(v, (int, float)):
                    continue
                if rule.get("active_above") is not None and v <= float(rule["active_above"]):
                    continue
                if (rule.get("max") is not None and v > float(rule["max"]) + tol) or \
                   (rule.get("min") is not None and v < float(rule["min"]) - tol):
                    reasons.append(f"מחוץ למעטפת הבטיחות: {rule['title']}")
                    break
        return reasons

    def apply(self, changes: dict, by: str = "student", log: str | None = None) -> float:
        reasons = self.check(changes)
        if reasons:
            raise ActionError(reasons)
        t = self.now()
        self.source.schedule(Change(t, "set", dict(changes), log, "student", by))
        self.actions.append({"t": t, "set": dict(changes), "by": by})
        return t

    # ---------------------------------------------------------------- reference instruments
    def reveal(self, channel: str, t: float) -> dict | None:
        """One reading of an instrument channel at time t (not after now). The flow decides whether the
        group may see it (a prediction first, docs/21 section 5.5); the engine only keeps the time gate."""
        if t > self.now() + 1e-9:
            return None
        v = self.source.reference(channel, t)
        return None if v is None else {"channel": channel, "t": round(t, 6), "value": v}
