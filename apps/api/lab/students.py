"""Per-student view over time, from the inquiry groups the student was a member of (docs/23, stage 10)."""
from __future__ import annotations

import time

from . import ability_report, brains
from .classview import NO_CLASS
from .flow.teacher import misconceptions as flow_misconceptions
from .lessons import MISCONCEPTIONS, Lesson


def _date(l: Lesson) -> str:
    return l.date or time.strftime("%Y-%m-%d", time.localtime(l.started))


def _rows(lessons, flows: dict, class_name: str):
    """The groups of the class's lessons, oldest lesson first."""
    for l in sorted(lessons, key=lambda x: x.started):
        if (l.class_name or NO_CLASS) != class_name or l.planned:
            continue
        for sid in l.session_ids:
            f = flows.get(sid)
            if f:
                yield l, f


def _mis(f) -> list[dict]:
    return [{"id": m, "label": MISCONCEPTIONS.get(m, m)} for m in flow_misconceptions(f)]


def overview(lessons, class_name: str, roster: list[dict], flows: dict) -> dict:
    rows = list(_rows(lessons, flows, class_name))
    out = []
    for st in roster:
        mine = [(l, f) for l, f in rows if st["id"] in f.members]
        sc = [ability_report.scores(f, l.closed) for l, f in mine if ability_report.counts(f, l.closed)]
        last = max((l for l, _ in mine), key=lambda l: l.started, default=None)
        mis = sorted({m for _, f in mine for m in flow_misconceptions(f)})
        out.append({
            "id": st["id"], "name": st["name"], "active": st["active"], "lessons": len(mine),
            "abilities": {a["id"]: a["class"] for a in ability_report.table({"": sc})["items"]} if sc else {},
            "finished": sum(bool(f.rec.get("ended")) for _, f in mine),
            "hints": round(sum(f.hints_used() for _, f in mine) / len(mine), 2) if mine else None,
            "misconceptions": [{"id": m, "label": MISCONCEPTIONS.get(m, m)} for m in mis],
            "last": _date(last) if last else None,
            "last_level": brains.level_tag(last.level)["level_label"] if last else None,
        })
    every = [ability_report.scores(f, l.closed) for l, f in rows if ability_report.counts(f, l.closed)]
    return {"class_name": class_name, "students": out, "unassigned_sessions": sum(1 for _, f in rows if not f.members),
            "sessions": len(rows),
            "abilities": [{"id": a["id"], "title": a["title"]} for a in ability_report.table({"": every})["items"]]}


def detail(lessons, class_name: str, roster: list[dict], student_id: str, flows: dict) -> dict | None:
    st = next((x for x in roster if x["id"] == student_id), None)
    if not st:
        return None
    names = {x["id"]: x["name"] for x in roster}
    inquiry, fsc = [], []
    for l, f in _rows(lessons, flows, class_name):
        if student_id not in f.members:
            continue
        sc = ability_report.scores(f, l.closed) if ability_report.counts(f, l.closed) else {}
        if sc:
            fsc.append(sc)
        vals = [v for v in sc.values() if v is not None]
        inquiry.append({"lesson": l.id, "session": f.id, "date": _date(l), **brains.level_tag(l.level),
                        "title": f.ex.get("title", f.exercise_id), "group": f.label,
                        "partners": [names.get(m, "?") for m in f.members if m != student_id],
                        "finished": bool(f.rec.get("ended")),
                        "confirmed": bool((f.rec.get("teacher_abilities") or {}).get("scores")),
                        "abilities": [{"id": a, "title": ability_report._title(a), "value": v} for a, v in sc.items()],
                        "total": sum(vals) if sc and len(vals) == len(sc) else None, "out_of": 2 * len(sc),
                        "teacher_note": " · ".join(x for x in (f.rec.get("teacher_note", ""), (f.rec.get("teacher_abilities") or {}).get("note", "")) if x),
                        "misconceptions": _mis(f)})
    return {"student": st, "inquiry": inquiry, "ability_mastery": ability_report.mastery(fsc)}
