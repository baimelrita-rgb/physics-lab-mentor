"""Lesson modules (docs/21, section 15; docs/23, stage 10): what a lesson turns on beyond the requirement
documents. The registry is data (content/modules.yaml); this module only reads it, works out the defaults for
an exercise and a level, and resolves what a lesson has on.
"""
from __future__ import annotations

from functools import lru_cache

import yaml

from . import brains, content


@lru_cache(maxsize=1)
def _doc() -> dict:
    return yaml.safe_load((content.CONTENT / "modules.yaml").read_text(encoding="utf-8")) or {}


def registry() -> dict[str, dict]:
    return dict(_doc().get("modules") or {})


def groups() -> dict[str, str]:
    return dict(_doc().get("groups") or {})


def source_of(exercise_id: str) -> str:
    """sim | recording | live: an inquiry exercise names its source; the older exercises are recordings."""
    from .flow import exercises as flow_exercises
    x = flow_exercises().get(exercise_id)
    return (x or {}).get("source", {}).get("kind", "recording") if x else "recording"


def default(mid: str, exercise_id: str = "", level: str = "") -> bool:
    m = registry()[mid]
    d = m.get("default", True)
    if m.get("locked"):
        return True
    if d == "by_level":
        return bool(brains.level(level).get("simple_default"))
    if isinstance(d, dict) and "by_source" in d:
        return bool(d["by_source"].get(source_of(exercise_id), False))
    return bool(d)


def options(exercise_id: str = "", level: str = "") -> list[dict]:
    """The prep screen: every module with its group, its default for this exercise and level, and whether it is locked."""
    g = groups()
    return [{"id": k, "title": m["title"], "what": m.get("what", ""), "group": m.get("group", ""),
             "group_title": g.get(m.get("group", ""), ""), "default": default(k, exercise_id, level),
             "locked": bool(m.get("locked"))} for k, m in registry().items()]


def resolve(chosen: dict | None, exercise_id: str = "", level: str = "") -> dict[str, bool]:
    """What a lesson has on: the teacher's choices over the defaults; a locked module is always on."""
    chosen = chosen or {}
    return {k: True if m.get("locked") else bool(chosen[k]) if k in chosen else default(k, exercise_id, level)
            for k, m in registry().items()}


def lesson_modules(lesson) -> dict[str, bool]:
    """A lesson's modules, with the settings it already had (lesson_field) as their source of truth. A lesson
    saved before modules existed gets the defaults of the rest."""
    out = resolve(getattr(lesson, "modules", None) or {}, lesson.exercise_id, getattr(lesson, "level", ""))
    for k, m in registry().items():
        if m.get("lesson_field") and not m.get("locked"):
            v = getattr(lesson, m["lesson_field"], None)
            if v is not None:                       # None: the module's own default (e.g. by the exercise's source)
                out[k] = bool(v)
    return out


def lesson_fields(chosen: dict | None) -> dict[str, bool]:
    """The lesson settings that the chosen modules set (only those the teacher sent)."""
    return {m["lesson_field"]: bool(chosen[k]) for k, m in registry().items()
            if m.get("lesson_field") and chosen and k in chosen and not m.get("locked")}
