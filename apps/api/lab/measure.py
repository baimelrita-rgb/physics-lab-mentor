"""Measurements (docs/21, section 5; docs/23, stage 3).

The units of evidence of the flow, all computed from run Points and the station file (brain 2):
    Window     a stretch of time: per channel mean ± spread, min, max; stable or not, and why
    Snapshot   one moment, every chosen channel (a measurement row)
    table      baseline / change / verify rows with differences and units
    match      can two readings be compared (same instance, moment, quantity, unit, kind)
    tolerance  is the range a student sets plausible against the sensor noise

Nothing here knows a channel by name: thresholds come from the station's sensors by role.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from . import brains, content


def channel_meta(station: dict, channel: str) -> dict:
    """Name, unit, role, source, kind and instance of a channel of this station."""
    meta = dict(content.channel_index().get(channel) or {})
    extra = next((c for c in station.get("extra_channels", []) if c["key"] == channel), None)
    if extra:
        meta.update(extra)
    meta.update((station.get("channel_attrs") or {}).get(channel, {}))
    meta["role"] = next((r for r, chs in station.get("roles", {}).items() if channel in chs), None)
    for ins in (station.get("instruments") or {}).values():
        if channel in ins["channels"]:
            meta.setdefault("source", "reference")
            meta["measures"] = ins["measures"]
    meta.setdefault("source", "station")
    meta.setdefault("kind", "continuous")
    meta.setdefault("unit", "")
    meta.setdefault("name", channel)
    return meta


def sensor(station: dict, channel: str) -> dict:
    m = channel_meta(station, channel)
    role = m.get("measures") or m.get("role") or ""
    return ((station.get("sensors") or {}).get("by_role") or {}).get(role, {})


def settle_s(station: dict, channel: str) -> float:
    """How long a channel needs after a change before a window there counts as settled: two time
    constants of its role (86 % of the way; the band and slope checks catch the rest), from brain 2."""
    dyn = ((station.get("model") or {}).get("dynamics") or {})
    role = channel_meta(station, channel).get("role") or ""
    return 2.0 * float((dyn.get("by_role") or {}).get(role, dyn.get("default_tau_s", 1.0)))


def decimals(station: dict, channel: str) -> int:
    res = sensor(station, channel).get("resolution")
    if not res:
        return 2
    return max(0, -int(math.floor(math.log10(float(res)) + 1e-9)))


def value_labels(station: dict, channel: str) -> dict:
    """How the values of a level or state channel are called (brain 2: `labels` of a state or of a control)."""
    for spec in [*(station.get("states") or {}).values(), *(station.get("controls") or {}).values()]:
        if spec.get("channel") == channel and spec.get("labels"):
            return dict(spec["labels"])
    return {}


def value_text(station: dict, channel: str, v) -> str:
    """A reading in words: a number with its unit, or a level by its name."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return fmt(station, channel, v)
    return "—" if v is None else value_labels(station, channel).get(str(v), str(v))


def fmt(station: dict, channel: str, v: float | None, signed: bool = False) -> str:
    if v is None:
        return "—"
    d = decimals(station, channel)
    if round(v, d) == 0:
        v = 0.0                                   # no "-0.00" for a difference that rounds to zero
    s = f"{v:+,.{d}f}" if signed else f"{v:,.{d}f}"
    unit = channel_meta(station, channel)["unit"]
    return f"{s} {unit}".strip()


# ---------------------------------------------------------------- windows

@dataclass
class ChannelStat:
    mean: float | str | None
    sd: float | None
    lo: float | None
    hi: float | None
    n: int
    unit: str
    quality: str            # ok | missing | stale


@dataclass
class Window:
    t0: float
    t1: float
    channels: dict[str, ChannelStat]
    stable: bool
    reasons: list[str]
    role: str = ""          # baseline | change | verify | series:<value> …
    by: str = "student"
    origin: str = "measurement"

    def to_dict(self) -> dict:
        return asdict(self)


def window(station: dict, points: list, channels: list[str], t0: float, t1: float,
           change_times: list[float] | None = None, min_s: float = 5.0, role: str = "") -> Window:
    """A window of the run, judged for stability. `change_times`: when anything changed in the run
    (scripted events, actions), so a window that starts too soon after one is called out."""
    pts = [p for p in points if t0 - 1e-9 <= p.t <= t1 + 1e-9]
    stats: dict[str, ChannelStat] = {}
    reasons: list[str] = []
    if t1 - t0 < min_s - 1e-9:
        reasons.append(f"החלון קצר מ־{min_s:g} שניות")
    for ch in channels:
        m = channel_meta(station, ch)
        vals = [p.values.get(ch) for p in pts]
        q = [p.quality.get(ch, "ok") for p in pts]
        if any(v is None for v in vals) or "missing" in q:
            stats[ch] = ChannelStat(None, None, None, None, len(vals), m["unit"], "missing")
            reasons.append(f"יש בחלון דגימה חסרה ב{m['name']}")
            continue
        if "stale" in q:
            reasons.append(f"הערך של {m['name']} בחלון ישן, לא נמדד ברגע הזה")
        if m.get("kind") != "continuous" or not all(isinstance(v, (int, float)) for v in vals):
            same = len(set(vals)) == 1
            stats[ch] = ChannelStat(vals[-1] if vals else None, None, None, None, len(vals), m["unit"], "stale" if "stale" in q else "ok")
            if not same:
                reasons.append(f"{m['name']} השתנה בתוך החלון")
            continue
        n = len(vals)
        mean = sum(vals) / n if n else None
        sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
        lo, hi = (min(vals), max(vals)) if n else (None, None)
        stats[ch] = ChannelStat(mean, sd, lo, hi, n, m["unit"], "stale" if "stale" in q else "ok")
        sens = sensor(station, ch)
        band, slope_lim = sens.get("stable_band"), sens.get("stable_slope")
        # the band is for readings a second apart (brain 2 calibrates it on 1 s recordings): denser samples
        # are averaged per second first, so a finer time step does not turn noise into "still moving"
        spread = _spread_per_second(pts, vals)
        if band is not None and n and spread > float(band) + 1e-9:
            reasons.append(f"הערכים עוד משתנים: {m['name']} נע ב־{fmt(station, ch, spread)} בתוך החלון")
        elif slope_lim is not None and n > 2:
            ts = [p.t for p in pts]
            tm = sum(ts) / n
            den = sum((t - tm) ** 2 for t in ts)
            slope = sum((t - tm) * (v - mean) for t, v in zip(ts, vals)) / den if den else 0.0
            if abs(slope) > float(slope_lim) + 1e-9:
                reasons.append(f"{m['name']} עדיין עולה או יורד בתוך החלון")
    for tc in change_times or []:
        late = max((settle_s(station, ch) for ch in channels), default=0.0)
        if tc <= t0 + 1e-9 and t0 - tc < late - 1e-9:
            reasons.append(f"החלון מתחיל {t0 - tc:.1f} שניות אחרי שינוי. חכו שהערכים יתייצבו")
            break
        if t0 < tc <= t1:
            reasons.append("יש שינוי בתוך החלון")
            break
    return Window(t0, t1, stats, not reasons, reasons, role)


def _spread_per_second(pts: list, vals: list) -> float:
    if not vals:
        return 0.0
    if len(pts) < 2 or pts[1].t - pts[0].t >= 1.0 - 1e-9:
        return max(vals) - min(vals)
    bins: dict[int, list[float]] = {}
    t0 = pts[0].t
    for p, v in zip(pts, vals):
        bins.setdefault(int((p.t - t0) // 1.0 + 1e-9), []).append(v)
    means = [sum(b) / len(b) for b in bins.values()]
    return max(means) - min(means)


def stable_now(station: dict, points: list, channels: list[str], now: float, seconds: float = 5.0,
               change_times: list[float] | None = None) -> dict:
    """The live indicator under the graphs: is the last stretch of `seconds` stable right now?"""
    if now < seconds - 1e-9:
        return {"stable": False, "label": "ממתין להתייצבות", "reasons": ["עוד לא עברו מספיק שניות"]}
    w = window(station, points, channels, now - seconds, now, change_times, seconds)
    return {"stable": w.stable, "label": "חלון יציב" if w.stable else "ממתין להתייצבות", "reasons": w.reasons}


# ---------------------------------------------------------------- snapshots

@dataclass
class Snapshot:
    t: float
    values: dict[str, dict]          # channel -> {value, unit, quality, age}
    label: str = ""
    by: str = "student"
    origin: str = "measurement"

    def to_dict(self) -> dict:
        return asdict(self)


def snapshot(station: dict, points: list, channels: list[str], t: float, label: str = "") -> Snapshot | None:
    """Every chosen channel at the sample nearest to t (not after it)."""
    before = [p for p in points if p.t <= t + 1e-9]
    if not before:
        return None
    p = before[-1]
    # REQ-M-07: each reading keeps where it came from and what kind of value it is, besides value, unit and quality
    vals = {ch: {"value": p.values.get(ch), "unit": channel_meta(station, ch)["unit"],
                 "quality": p.quality.get(ch, "ok"), "age": p.age.get(ch, 0.0),
                 "source": channel_meta(station, ch).get("source", "station"),
                 "value_kind": channel_meta(station, ch).get("value_kind")} for ch in channels}
    return Snapshot(p.t, vals, label)


# ---------------------------------------------------------------- comparison table

def table(station: dict, rows: list[Window | Snapshot], channels: list[str]) -> list[dict]:
    """Rows in order, each value with its unit, and the difference from the first row (the baseline)."""
    def value(r, ch):
        if isinstance(r, Window):
            s = r.channels.get(ch)
            return None if s is None else s.mean
        return (r.values.get(ch) or {}).get("value")

    out, base = [], rows[0] if rows else None
    for r in rows:
        cells = []
        for ch in channels:
            v = value(r, ch)
            b = value(base, ch) if base is not None else None
            diff = (v - b) if r is not base and isinstance(v, (int, float)) and isinstance(b, (int, float)) else None
            sd = r.channels[ch].sd if isinstance(r, Window) and ch in r.channels else None
            cells.append({"channel": ch, "value": v, "text": value_text(station, ch, v),
                          "sd": sd, "diff": diff, "diff_text": fmt(station, ch, diff, signed=True) if diff is not None else ""})
        label = r.role if isinstance(r, Window) else r.label
        when = f"{round(r.t0, 1):g}–{round(r.t1, 1):g}" if isinstance(r, Window) else f"{round(r.t, 1):g}"
        out.append({"label": label, "when": when, "cells": cells})
    return out


# ---------------------------------------------------------------- comparing two readings

def match(station: dict, a: dict, b: dict, sync_tol: float = 1.0) -> list[str]:
    """Why two readings ({channel, t}) cannot be compared; empty = comparable. Each reason names the
    mismatch, so the group can fix its own choice (docs/21, section 5.4)."""
    ma, mb = channel_meta(station, a["channel"]), channel_meta(station, b["channel"])
    out = []
    qa, qb = ma.get("measures") or ma.get("role"), mb.get("measures") or mb.get("role")
    if qa != qb:
        out.append(f"הקריאות מודדות גדלים שונים: {ma['name']} ו{mb['name']}")
    if ma.get("instance") != mb.get("instance"):
        out.append(f"בחרתם מופעים שונים: {ma.get('instance') or '—'} ו־{mb.get('instance') or '—'}")
    if ma["unit"] != mb["unit"]:
        out.append(f"יחידות שונות: {ma['unit']} ו־{mb['unit']}")
    if (ma.get("value_kind") or "") != (mb.get("value_kind") or ""):
        out.append("סוג הערך שונה (אפקטיבי מול שיא)")
    if abs(float(a["t"]) - float(b["t"])) > sync_tol + 1e-9:
        out.append(f"הקריאות מרגעים שונים: שנייה {round(a['t'], 1):g} ושנייה {round(b['t'], 1):g}")
    return out


# ---------------------------------------------------------------- the range a student sets

def tolerance(station: dict, channel: str, half_width: float, expected_change: float | None = None) -> dict:
    """Is ± half_width a sensible acceptance range for this channel? Too narrow: inside the sensor noise.
    Too wide: it could not tell the expected change from no change. (docs/24, choice 3)"""
    sens = sensor(station, channel)
    noise = float(sens.get("noise") or 0.0)
    res = float(sens.get("resolution") or 0.0)
    floor = max(2.0 * noise, res)
    if half_width < floor - 1e-12:
        return {"ok": False, "verdict": "too_narrow",
                "text": f"צר מהרעש של החיישן (±{fmt(station, channel, floor)}). גם בלי שום שינוי הערך יצא מהטווח"}
    if expected_change is not None and half_width >= abs(expected_change) / 2.0:
        return {"ok": False, "verdict": "too_wide",
                "text": f"רחב מכדי להכריע: גם שינוי של {fmt(station, channel, abs(expected_change))} ייכנס לטווח"}
    return {"ok": True, "verdict": "ok", "text": "סביר"}


def station_of(station_type: str | None) -> dict:
    return brains.station(station_type)


def _register():
    from . import registry
    registry.implement("capture", "window", window)
    registry.implement("capture", "snapshot", snapshot)


_register()
