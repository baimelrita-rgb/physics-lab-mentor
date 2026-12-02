"""The generic station model (docs/21, section 4.2; docs/23, stage 2).

Three layers, as in a digital twin:
    truth      what physically happens: operating points (table) + expressions + first-order dynamics
    reported   what the station's sensors show: truth + noise, display resolution, sensor faults
    reference  independent instruments: truth + their own noise (revealed only through the engine)

Nothing here knows a motor. Controls, states, roles, channels, the table, the formulas, noise and the
allowed faults all come from the station file (brain 2) and the scenario (brain 3). Faults are generic
transforms (registry kind "fault") applied in one layer to a role or a channel.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .. import content
from ..expr import evaluate

TRUTH, REPORTED = "truth", "reported"
TRUTH_FAULTS = {"zero", "couple", "state"}      # change what happens
REPORTED_FAULTS = {"offset", "scale", "missing", "stale", "freeze"}   # change only what is shown


@dataclass
class Fault:
    kind: str
    args: dict
    t0: float

    @property
    def layer(self) -> str:
        return TRUTH if self.kind in TRUTH_FAULTS else REPORTED


@dataclass
class Point:
    """One sample of every channel at time t (seconds from the run start)."""
    t: float
    values: dict[str, float | str | None]
    quality: dict[str, str] = field(default_factory=dict)       # ok | missing | stale
    age: dict[str, float] = field(default_factory=dict)         # seconds since the shown value was measured


class ModelError(ValueError):
    pass


class StationModel:
    def __init__(self, station: dict, initial: dict):
        self.st = station
        m = station.get("model") or {}
        self.params = dict(m.get("params") or {})
        self.table = list(m.get("table") or [])
        self.expr = dict(m.get("expr") or {})
        self.role_expr = dict(m.get("roles") or {})
        dyn = m.get("dynamics") or {}
        self.tau_default = float(dyn.get("default_tau_s", 1.0))
        self.tau_by_role = dict(dyn.get("by_role") or {})
        self.controls_spec = station.get("controls") or {}
        self.states_spec = station.get("states") or {}
        self.controls = {k: v for k, v in initial.items() if k in self.controls_spec}
        self.states = {k: s["values"][0] for k, s in self.states_spec.items()}
        self.states.update({k: v for k, v in initial.items() if k in self.states_spec})
        self.faults: list[Fault] = []
        # role <-> channel maps, and the attributes of each channel
        self.role_channels = {r: list(chs) for r, chs in station.get("roles", {}).items()}
        self.channel_role = {c: r for r, chs in self.role_channels.items() for c in chs}
        attrs = {c["key"]: c for c in station.get("extra_channels", [])}
        for k, a in (station.get("channel_attrs") or {}).items():
            attrs[k] = {**attrs.get(k, {}), **a}
        self.attrs = attrs
        self.sensors = (station.get("sensors") or {}).get("by_role") or {}
        self.instruments = station.get("instruments") or {}
        self.reference_channels = {c for ins in self.instruments.values() for c in ins["channels"]}

    # ---------------------------------------------------------------- truth
    def modelled_roles(self) -> list[str]:
        return [r for r in self.role_expr if r in self.role_channels]

    def channels(self) -> list[str]:
        """Channels this model produces (station + command + state), without the reference instruments."""
        return [c for r in self.modelled_roles() for c in self.role_channels[r]]

    def _env(self, controls: dict | None = None, states: dict | None = None) -> dict:
        env = {**self.params, **(controls if controls is not None else self.controls),
               **(states if states is not None else self.states)}
        hits = [row for row in self.table if all(env.get(k) == v for k, v in row["when"].items())]
        if self.table and not hits:
            raise ModelError(f"no operating point for {env}")
        for row in hits:
            for k, v in row["set"].items():
                env[k] = evaluate(v, env)
        for k, v in self.expr.items():
            env[k] = evaluate(v, env)
        return env

    def operating_point(self, controls: dict | None = None, states: dict | None = None) -> dict[str, float | str]:
        """The steady value of every modelled role for these controls and states (truth, before faults)."""
        env = self._env(controls, states)
        out = {r: evaluate(self.role_expr[r], env) for r in self.modelled_roles()}
        for name, spec in self.states_spec.items():
            zero = ((spec.get("on_enter") or {}).get((states or self.states).get(name)) or {}).get("zero", [])
            for r in zero:
                if r in out:
                    out[r] = 0.0
        return out

    def targets(self) -> dict[str, float | str | None]:
        """The steady value of every channel now, after truth-layer faults."""
        op = self.operating_point()
        out: dict[str, float | str | None] = {}
        for r, v in op.items():
            for c in self.role_channels[r]:
                out[c] = v
        for f in self.faults:
            if f.kind == "zero":
                for c in self._fault_channels(f.args):
                    out[c] = 0.0
            elif f.kind == "couple":
                factor = float(f.args.get("factor", 1.0))
                for c in self._fault_channels({k: v for k, v in f.args.items() if k != "instance"}):
                    if self.attrs.get(c, {}).get("instance") != f.args.get("instance") and isinstance(out.get(c), (int, float)):
                        out[c] = out[c] * factor
        return out

    def instant_channels(self) -> set[str]:
        """Channels a truth fault or a state acts on at once (a broken conductor, a blocked output):
        physical faults are steps, not first-order transitions."""
        out: set[str] = set()
        for f in self.faults:
            if f.kind in ("zero", "couple"):
                out |= set(self._fault_channels({k: v for k, v in f.args.items() if not (f.kind == "couple" and k == "instance")}))
        for name, spec in self.states_spec.items():
            for r in ((spec.get("on_enter") or {}).get(self.states.get(name)) or {}).get("zero", []):
                out |= set(self.role_channels.get(r, []))
        return out

    def tau(self, channel: str) -> float:
        return float(self.tau_by_role.get(self.channel_role.get(channel, ""), self.tau_default))

    def _fault_channels(self, args: dict) -> list[str]:
        if "channel" in args:
            return [args["channel"]]
        chs = self.role_channels.get(args.get("role", ""), [])
        if "instance" in args:
            chs = [c for c in chs if self.attrs.get(c, {}).get("instance") == args["instance"]]
        return chs

    # ---------------------------------------------------------------- changes
    def set(self, changes: dict):
        for k, v in changes.items():
            if k in self.controls_spec:
                self.controls[k] = v
            elif k in self.states_spec:
                if v not in self.states_spec[k]["values"]:
                    raise ModelError(f"state {k} has no value {v}")
                self.states[k] = v
            else:
                raise ModelError(f"{k} is not a control or a state")

    def inject(self, faults: dict, t: float):
        allowed = set((self.st.get("faults") or {}).get("allowed", []))
        for kind, args in faults.items():
            if kind not in allowed:
                raise ModelError(f"fault {kind} is not allowed at this station")
            if kind == "state":
                self.set(args)
            else:
                self.faults.append(Fault(kind, dict(args or {}), t))

    # ---------------------------------------------------------------- reported and reference layers
    def noise(self, channel: str) -> float:
        if channel in self.reference_channels:
            ins = next(i for i in self.instruments.values() if channel in i["channels"])
            return float(ins.get("noise", 0.0))
        return float(self.sensors.get(self.channel_role.get(channel, ""), {}).get("noise", 0.0))

    def resolution(self, channel: str) -> float | None:
        role = self.channel_role.get(channel, "")
        if channel in self.reference_channels:
            ins = next(i for i in self.instruments.values() if channel in i["channels"])
            role = ins["measures"]
        r = self.sensors.get(role, {}).get("resolution")
        return float(r) if r else None

    def reference_source(self, channel: str) -> str | None:
        """The truth channel an instrument channel measures (same role, same instance)."""
        for ins in self.instruments.values():
            if channel in ins["channels"]:
                inst = self.attrs.get(channel, {}).get("instance")
                for c in self.role_channels.get(ins["measures"], []):
                    if self.attrs.get(c, {}).get("instance") == inst:
                        return c
        return None


def noisy(value, sigma: float, seed: int, channel: str, k: int, resolution: float | None):
    """Truth + gaussian noise, rounded to the display resolution. Deterministic per (seed, channel, sample)."""
    if not isinstance(value, (int, float)):
        return value
    v = float(value)
    if sigma > 0 and v != 0.0:
        v += random.Random(f"{seed}:{channel}:{k}").gauss(0.0, sigma)
    if resolution:
        v = round(round(v / resolution) * resolution, 6)
    return v


def unit_of(channel: str, station: dict) -> str:
    meta = content.channel_index().get(channel)
    if meta:
        return meta.get("unit", "")
    extra = next((c for c in station.get("extra_channels", []) if c["key"] == channel), {})
    return extra.get("unit", "")


def lag(prev, target, dt: float, tau: float):
    """First-order step of one channel toward its target. Text values (levels, states) change at once."""
    if not isinstance(target, (int, float)) or not isinstance(prev, (int, float)):
        return target
    return target + (prev - target) * math.exp(-dt / tau) if tau > 0 else target
