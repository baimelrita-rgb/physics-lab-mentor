"""The three brains as data (architecture doc: "שלושת המוחות כנתונים").

    brain 1 · knowledge   content/brains/knowledge.yaml      concepts, cards, hypotheses, misconceptions
    brain 2 · stations    content/brains/stations/*.yaml     station types: path, channel roles
    brain 3 · labels      content/brains/labels.yaml         what really happened in each recording

`problems()` checks the brains against each other and against the recordings; the server refuses
to start on a broken brain (app startup), and the tests run the same checks.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from . import content

BRAINS = content.CONTENT / "brains"
DIRECTIONS = ("up", "down")
REL = 0.02          # a change smaller than 2 % of the level does not count as a change


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache
def knowledge() -> dict:
    return _load(BRAINS / "knowledge.yaml")


@lru_cache
def stations() -> dict[str, dict]:
    return {d["id"]: d for d in (_load(p) for p in sorted((BRAINS / "stations").glob("*.yaml")))}


@lru_cache
def labels() -> dict[str, dict]:
    return _load(BRAINS / "labels.yaml").get("labels", {})


@lru_cache
def moves() -> dict:
    """Why the mentor said what it said (content/brains/moves.yaml)."""
    return _load(BRAINS / "moves.yaml")


INTENT_MOVE = {"definition": "definition", "confusion": "confusion", "distress": "distress", "hazard": "hazard",
               "struggling": "struggling", "offensive": "offensive", "language": "confusion",
               "off_topic": "off_topic", "answer_request": "answer_request", "unclear": "unclear"}


def explain(move: str, source: str = "static", provider: str = "", state: str = "") -> dict:
    """{move, why, label, source, source_label} for a mentor reply. Unknown moves read as a probe."""
    data = moves()
    m = move if move in data["moves"] else ("hint" if move.startswith("hint") else "probe")
    tag = "simulated" if source == "llm" and provider == "simulated" else source
    why = (data.get("by_state", {}).get(m) or {}).get(state) or data["moves"][m]["why"]
    return {"move": m, "why": why, "label": data["moves"][m]["teacher"],
            "source": source, "source_label": data["sources"].get(tag, data["sources"]["static"])}


def reload():
    for f in (knowledge, stations, labels, moves):
        f.cache_clear()


def station(type_id: str = "ST-MOT-VFD") -> dict:
    return stations()[type_id]


def role_channels(type_id: str, role: str) -> list[str]:
    return list(station(type_id)["roles"].get(role, []))


def role_of(type_id: str, channel: str) -> str | None:
    return next((r for r, chs in station(type_id)["roles"].items() if channel in chs), None)


def station_view(type_id: str = "ST-MOT-VFD") -> dict:
    """What the screens need to draw a station: title and energy path."""
    s = station(type_id)
    return {"id": s["id"], "title": s["title"], "short": s.get("short", ""), "path": s["path"]}


# ---------------------------------------------------------------- data checks
def _series(rec, channel: str, a: int, b: int) -> list:
    return [rec.samples[t] for t in range(max(0, a), min(b, rec.duration) + 1)]


def _mean(rec, channel: str, a: int, b: int) -> float | None:
    vals = [s.values.get(channel) for s in _series(rec, channel, a, b)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _quality(rec, channel: str, t: int) -> str:
    meta = content.channel_index().get(channel, {})
    s = rec.samples[t]
    if s.values.get(channel) is None:
        return "missing"
    if meta.get("quality") and s.flags.get(meta["quality"]) not in (None, "ok"):
        return s.flags[meta["quality"]]
    return "ok"


def label_windows(label: dict, duration: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """(before, after) windows of a label: before the change, and once it has settled."""
    a, b = label["change"]
    end = label.get("hold", [b, b])[1] if label.get("hold") else duration
    return (0, max(0, a - 1)), (min(b + 1, duration), min(end, duration))


def check_label(rid: str, label: dict, recordings: dict) -> list[str]:
    """Does the label say what the data show? Returns problems (empty = consistent)."""
    from .ingest import resolve
    out = []
    rec = resolve(recordings, rid)
    if rec is None:
        return [f"{rid}: no such recording in data/"]
    st = label.get("station_type")
    if st not in stations():
        return [f"{rid}: unknown station type {st}"]
    known = {c for chs in station(st)["roles"].values() for c in chs}
    before, after = label_windows(label, rec.duration - 1)
    for ch, d in (label.get("effects") or {}).items():
        if ch not in known:
            out.append(f"{rid}: effect channel {ch} is not on station {st}")
            continue
        if d not in DIRECTIONS:
            out.append(f"{rid}: {ch} direction must be up or down")
            continue
        a, b = _mean(rec, ch, *before), _mean(rec, ch, *after)
        if a is None or b is None:
            out.append(f"{rid}: {ch} has no data before or after the change")
            continue
        moved = (b - a) / max(abs(a), 1e-9)
        if (d == "up" and moved <= REL) or (d == "down" and moved >= -REL):
            out.append(f"{rid}: label says {ch} goes {d}, data: {a:.3g} -> {b:.3g}")
    for ch in label.get("steady") or []:
        if ch not in known:
            out.append(f"{rid}: steady channel {ch} is not on station {st}")
            continue
        a, b = _mean(rec, ch, *before), _mean(rec, ch, *after)
        if a is not None and b is not None and abs(b - a) / max(abs(a), 1e-9) > REL:
            out.append(f"{rid}: label says {ch} stays, data: {a:.3g} -> {b:.3g}")
    for f in label.get("faults") or []:
        lo, hi = f["window"]
        bad = [t for t in range(lo, min(hi, rec.duration - 1) + 1) if _quality(rec, f["channel"], t) == f["kind"]]
        if len(bad) < (min(hi, rec.duration - 1) - lo + 1) * 0.8:
            out.append(f"{rid}: label says {f['channel']} is {f['kind']} in {lo}-{hi}, data agree in {len(bad)} seconds")
    return out


def problems(recordings: dict | None = None) -> list[str]:
    """Cross-checks of the three brains. Empty list = all consistent."""
    k, out = knowledge(), []
    cards, concepts, hyps, mis = k.get("cards", {}), k.get("concepts", {}), k.get("hypotheses", {}), k.get("misconceptions", {})
    for cid, c in concepts.items():
        if c.get("card") not in cards:
            out.append(f"concept {cid}: card {c.get('card')} missing")
        for r in c.get("requires", []):
            if r not in concepts:
                out.append(f"concept {cid}: requires unknown {r}")
        for q in c.get("checks", []):
            if not all(isinstance(x, str) for x in q["choices"]):
                out.append(f"concept {cid}: every choice must be text (quote values with commas)")
            if not 0 <= q["answer"] < len(q["choices"]):
                out.append(f"concept {cid}: check answer out of range")
    for hid, h in hyps.items():
        for c in h.get("concepts", []):
            if c not in concepts:
                out.append(f"hypothesis {hid}: unknown concept {c}")
        for other, m in (h.get("confusions") or {}).items():
            if other not in hyps or m not in mis:
                out.append(f"hypothesis {hid}: confusion {other}->{m} unknown")
    for sid, s in stations().items():
        groups = {g["id"] for g in content.channels()["groups"]}
        for node in s.get("path", []):
            for g in node.get("groups", []):
                if g not in groups:
                    out.append(f"station {sid}: path group {g} not in channels.yaml")
        idx = content.channel_index()
        for role, chs in s.get("roles", {}).items():
            for ch in chs:
                if ch not in idx:
                    out.append(f"station {sid}: role {role} channel {ch} not in channels.yaml")
    for rid, lab in labels().items():
        if lab.get("cause") not in hyps:
            out.append(f"label {rid}: unknown cause {lab.get('cause')}")
        if recordings is not None:
            out += check_label(rid, lab, recordings)
    return out
