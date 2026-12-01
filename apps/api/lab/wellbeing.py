"""Words a teacher must see at once (QA A-09, improvement plan A1/L9). The word lists are data:
content/brains/safety.yaml, plus each station type's own hazard words (brain 2). Checked on every
free text a student writes, in code and before any model.

    hazard    -> the group's station is put on hold until the teacher checks it
    distress  -> urgent alert; the mentor answers with a calm message only
    struggling-> "קשה לי", "עזרה": a warm reply, the group's hand goes up (not a crisis)
    offensive -> quiet alert; the exercise goes on
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import content


@lru_cache
def _brain() -> dict:
    import yaml
    return yaml.safe_load((content.CONTENT / "brains" / "safety.yaml").read_text(encoding="utf-8")) or {}


def _station_hazards(station_type: str) -> list[str]:
    from . import brains
    try:
        return list((brains.station(station_type).get("safety") or {}).get("hazard_words") or [])
    except KeyError:
        return []


def briefing(station_type: str = "ST-MOT-VFD") -> list[dict]:
    from . import brains
    try:
        return list((brains.station(station_type).get("safety") or {}).get("briefing") or [])
    except KeyError:
        return []


def reply(kind: str) -> str:
    return (_brain().get("replies") or {}).get(kind, "")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


PREFIX = "[והשבלכמ]{0,2}"     # Hebrew prefix letters: "וזונה", "שמטומטם"


def _has(t: str, words: list[str], whole: bool = False) -> bool:
    for w in words:
        w = _norm(w)
        if whole:
            if re.search(rf"(^|\W){PREFIX}{re.escape(w)}($|\W)", t):
                return True
        elif w in t:
            return True
    return False


def scan(text: str, station_type: str = "ST-MOT-VFD") -> str | None:
    """hazard, distress, offensive, struggling or None. Hazard first: it is about what is happening now."""
    t, b = _norm(text), _brain()
    if _has(t, list(b.get("hazard") or []) + _station_hazards(station_type), whole=True):
        return "hazard"
    if _has(t, b.get("distress") or []):
        return "distress"
    if _has(t, b.get("offensive") or [], whole=True):
        return "offensive"
    if _has(t, b.get("struggling") or [], whole=True):
        return "struggling"
    return None
