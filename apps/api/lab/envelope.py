"""Safety envelope checker: runs the limit rules over measurements (Brain 1 · limits guide).

The station's own hardware protections are Talem's and independent of this system:
this checker only raises alerts. A missing value never counts as within or outside a limit.
"""
from __future__ import annotations

from functools import lru_cache

import yaml

from . import content


@lru_cache
def _base() -> list[dict]:
    """Every station type's rules (brain 2 `envelope`: a file per station type). A rule names its own
    channels, so the rules of one station never apply to another's readings."""
    files = [content.CONTENT / "envelope.yaml"]
    for st in sorted((content.CONTENT / "brains" / "stations").glob("*.yaml")):
        rel = (yaml.safe_load(st.read_text(encoding="utf-8")) or {}).get("envelope")
        if rel and (content.ROOT / rel) not in files:
            files.append(content.ROOT / rel)
    return [r for f in files if f.exists() for r in yaml.safe_load(f.read_text(encoding="utf-8"))["rules"]]


def rules() -> list[dict]:
    """The rules, with the school's approvals (round 2, 6.3): a coordinator confirms a threshold after
    checking it with Talem; the approval is kept with who and when, beside the repository file."""
    ok = content.overrides().get("envelope", {})
    return [dict(r, **ok[r["id"]]) if r["id"] in ok else r for r in _base()]


def approve(rule_id: str, user: str, note: str = ""):
    import time
    if rule_id not in {r["id"] for r in _base()}:
        raise KeyError(rule_id)
    layer = content.overrides()
    layer.setdefault("envelope", {})[rule_id] = {"status": "approved", "approved_by": user,
                                                 "approved_at": time.strftime("%Y-%m-%d"), "approval_note": note[:200]}
    from .editor import _save
    _save(layer)
    _cache.clear()                                    # cached events carry the status


def _level(rule: dict, value: float) -> str | None:
    lo, hi = rule.get("min"), rule.get("max")
    if rule.get("active_above") is not None and value <= rule["active_above"]:
        return None
    tol = rule.get("tolerance", 0)
    if (hi is not None and value > hi + tol) or (lo is not None and value < lo - tol):
        return "stop"
    if hi is not None and rule.get("warn_ratio") and value >= hi * rule["warn_ratio"]:
        return "warn"
    return None


def scan(values_by_t: list[tuple[int, dict]]) -> list[dict]:
    """Check a time series [(t, {channel: value|None})] in order.

    Returns one event per rule and level, at the first second the condition has held for hold_s:
    {rule, title, level, t, channel, value, limit, status}.
    """
    events = []
    for rule in rules():
        for level in ("warn", "stop"):
            run_start, hit = None, None
            for t, vals in values_by_t:
                worst = None
                for ch in rule["channels"]:
                    v = vals.get(ch)
                    if v is None:
                        continue
                    lv = _level(rule, v)
                    if lv == "stop" or (lv == "warn" and level == "warn"):
                        worst = (ch, v)
                        break
                if worst:
                    run_start = t if run_start is None else run_start
                    if t - run_start + 1 >= rule.get("hold_s", 1):
                        hit = (t, *worst)
                        break
                else:
                    run_start = None
            if hit:
                t, ch, v = hit
                hi = rule.get("max")
                limit = hi if hi is not None and v >= hi * (rule.get("warn_ratio") or 1) else rule.get("min")
                events.append({"rule": rule["id"], "title": rule["title"], "level": level, "t": t,
                               "channel": ch, "value": v, "limit": limit, "status": rule["status"]})
    # A "warning" whose value is already past the limit is the stop itself: keep only the stop.
    by_id = {r["id"]: r for r in rules()}
    stopped = {e["rule"] for e in events if e["level"] == "stop"}
    events = [e for e in events
              if not (e["level"] == "warn" and e["rule"] in stopped and _level(by_id[e["rule"]], e["value"]) == "stop")]
    return sorted(events, key=lambda e: (e["t"], e["level"] != "stop"))


_cache: dict[str, list[dict]] = {}


def for_recording(recording) -> list[dict]:
    """Envelope events of a whole recording (recordings never change, so this is cached)."""
    if recording.run_id not in _cache:
        _cache[recording.run_id] = scan([(smp.t, smp.values) for smp in recording.samples])
    return _cache[recording.run_id]
