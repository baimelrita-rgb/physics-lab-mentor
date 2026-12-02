"""Data sources behind one interface (docs/21, section 4.1; docs/23, stage 2).

    SimSource        a scenario played on the station model; responds to actions
    RecordingSource  a recorded run (the CSV files of today); actions pick a recorded branch

Both give Points on one time axis, a log of events, and reference readings. The live station source
(read only, actions become guided setup cards) comes later (docs/23, "after").
"""
from __future__ import annotations

from dataclasses import dataclass

from .. import content
from .model import REPORTED, Point, StationModel, lag, noisy


@dataclass
class Change:
    t: float
    kind: str                 # set | inject
    payload: dict
    log: str | None = None
    visible_to: str = "student"
    origin: str = "scenario"  # scenario | teacher | student
    event_id: str | None = None


class SimSource:
    kind = "sim"

    def __init__(self, station: dict, scenario: dict, seed: int | None = None):
        self.st, self.sc = station, scenario
        self.seed = int(scenario["seed"] if seed is None else seed)
        self.dt = float(scenario.get("dt", 1.0))
        self.duration = float(scenario["duration_s"])
        self.changes: list[Change] = []
        for ev in scenario.get("events", []):
            if "at_s" in ev["when"]:
                self.schedule_event(ev, float(ev["when"]["at_s"]), origin="scenario")
        self._reset()

    # ---------------------------------------------------------------- scheduling
    def schedule_event(self, ev: dict, t: float, origin: str):
        if ev.get("set"):
            self.schedule(Change(t, "set", ev["set"], ev.get("log"), ev.get("visible_to", "student"), origin, ev["id"]))
        if ev.get("inject"):
            self.schedule(Change(t, "inject", ev["inject"], None if ev.get("set") else ev.get("log"),
                                 ev.get("visible_to", "student"), origin, ev["id"]))
        then = ev.get("then")
        if then:
            self.schedule_event({"id": ev["id"] + ":then", **{k: v for k, v in then.items() if k != "after_s"}},
                                t + float(then["after_s"]), origin)

    def schedule(self, ch: Change):
        horizon = (len(self._points) - 1) * self.dt if getattr(self, "_points", None) else -1.0
        self.changes.append(ch)
        self.changes.sort(key=lambda c: c.t)
        if ch.t <= horizon:                      # a change in the computed past: recompute, deterministically
            self._reset()
            self.advance_to(horizon)

    # ---------------------------------------------------------------- simulation
    def _reset(self):
        self.model = StationModel(self.st, self.sc["initial"])
        self._points: list[Point] = []
        self._refs: list[dict[str, float]] = []
        self._truth: dict = {}
        self._frozen: dict[str, tuple[float, float | None]] = {}
        self._applied = 0

    def advance_to(self, t: float):
        last = min(t, self.duration)
        while len(self._points) * self.dt <= last + 1e-9:
            self._step(len(self._points))

    def _step(self, k: int):
        t = round(k * self.dt, 6)
        while self._applied < len(self.changes) and self.changes[self._applied].t <= t + 1e-9:
            ch = self.changes[self._applied]
            if ch.kind == "set":
                self.model.set(ch.payload)
            else:
                self.model.inject(ch.payload, ch.t)
            self._applied += 1
        target = self.model.targets()
        instant = self.model.instant_channels()
        for c, v in target.items():
            first = k == 0 or c not in self._truth or c in instant
            self._truth[c] = v if first else lag(self._truth[c], v, self.dt, self.model.tau(c))
        values, quality, age = {}, {}, {}
        for c in self.model.channels():
            values[c] = noisy(self._truth.get(c), self.model.noise(c), self.seed, c, k, self.model.resolution(c))
            quality[c], age[c] = "ok", 0.0
        for f in self.model.faults:
            if f.layer != REPORTED:
                continue
            for c in self.model._fault_channels(f.args):
                if c not in values or (f.args.get("for_s") is not None and t > f.t0 + float(f.args["for_s"])):
                    continue
                if f.kind == "offset" and isinstance(values[c], (int, float)):
                    values[c] = round(values[c] + float(f.args.get("value", 0.0)), 6)
                elif f.kind == "scale" and isinstance(values[c], (int, float)):
                    values[c] = round(values[c] * float(f.args.get("factor", 1.0)), 6)
                elif f.kind == "missing":
                    values[c], quality[c] = None, "missing"
                elif f.kind in ("stale", "freeze"):
                    t_held, v_held = self._frozen.setdefault(f"{f.kind}:{c}", (t, values[c]))
                    values[c] = v_held
                    if f.kind == "stale":
                        quality[c], age[c] = "stale", round(t - t_held, 6)
        refs = {}
        for rc in self.model.reference_channels:
            src = self.model.reference_source(rc)
            if src is not None:
                refs[rc] = noisy(self._truth.get(src), self.model.noise(rc), self.seed, rc, k, self.model.resolution(rc))
        self._points.append(Point(t, values, quality, age))
        self._refs.append(refs)

    # ---------------------------------------------------------------- reading
    def samples(self, t0: float, t1: float) -> list[Point]:
        self.advance_to(t1)
        return [p for p in self._points if t0 - 1e-9 <= p.t <= t1 + 1e-9]

    def reference(self, channel: str, t: float) -> float | None:
        self.advance_to(t)
        k = min(int(round(t / self.dt)), len(self._refs) - 1)
        return self._refs[k].get(channel) if k >= 0 else None

    def channels(self) -> list[str]:
        return self.model.channels()

    def events(self, t0: float, t1: float) -> list[Change]:
        return [c for c in self.changes if t0 - 1e-9 <= c.t <= t1 + 1e-9]


class RecordingSource:
    """A recorded run (ingest.Recording) on the same interface. Quality and age come from the channel
    metadata (quality flag column, source time column), as in the recording exercises of today."""
    kind = "recording"

    def __init__(self, station: dict, recording, branches: dict | None = None, recordings: dict | None = None):
        self.st, self.rec = station, recording
        self.dt = 1.0
        self.duration = float(recording.duration)
        self.branches = branches or {}
        self.recordings = recordings or {}
        self.changes: list[Change] = []

    def channels(self) -> list[str]:
        return [c for c in content.channel_index() if c in self.rec.samples[0].values]

    def _point(self, k: int) -> Point:
        from ..ingest import _parse_time
        s = self.rec.samples[k]
        values, quality, age = {}, {}, {}
        for c, meta in content.channel_index().items():
            if c not in s.values:
                continue
            v, q, a = s.values[c], "ok", 0.0
            if meta.get("quality") and s.flags.get(meta["quality"]) not in (None, "ok"):
                q = s.flags[meta["quality"]]
            if meta.get("source_time") and s.flags.get(meta["source_time"]):
                a = float((s.timestamp - _parse_time(s.flags[meta["source_time"]])).total_seconds())
            if v is None:
                q = "missing"
            elif a > 1 and q == "ok":
                q = "stale"
            values[c], quality[c], age[c] = v, q, a
        return Point(float(s.t), values, quality, age)

    def samples(self, t0: float, t1: float) -> list[Point]:
        return [self._point(k) for k in range(len(self.rec.samples)) if t0 - 1e-9 <= self.rec.samples[k].t <= t1 + 1e-9]

    def reference(self, channel: str, t: float) -> float | None:
        return None                                  # a recording file has no instrument columns (stage 9)

    def events(self, t0: float, t1: float) -> list[Change]:
        return [c for c in self.changes if t0 - 1e-9 <= c.t <= t1 + 1e-9]
