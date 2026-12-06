"""Per-student view over time, from the sessions the student was a member of."""
from __future__ import annotations

import time

from . import ability_report, brains, content
from .flow.teacher import misconceptions as flow_misconceptions
from .classview import FINISHED, NO_CLASS, _avg, final_scores
from .session import Session
from .grading import total
from .teacher import MISCONCEPTIONS, RUBRIC, STATE_LABEL, Lesson, misconceptions_of


def _date(l: Lesson) -> str:
    return l.date or time.strftime("%Y-%m-%d", time.localtime(l.started))


def _rows(lessons: list[Lesson], sessions: dict[str, Session], class_name: str):
    for l in sorted(lessons, key=lambda x: x.started):
        if (l.class_name or NO_CLASS) != class_name or l.planned:
            continue
        for sid in l.session_ids:
            if sid in sessions:
                yield l, sessions[sid]


def _score01(sc: list) -> float | None:
    xs = [x for x in sc if x is not None]
    return sum(xs) / (2 * len(xs)) if xs else None


def _flow_rows(lessons, flows, class_name: str):
    """The inquiry groups of the class's lessons (docs/23, stage 10), graded by abilities."""
    for l in sorted(lessons, key=lambda x: x.started):
        if (l.class_name or NO_CLASS) != class_name or l.planned:
            continue
        for sid in l.session_ids:
            f = (flows or {}).get(sid)
            if f:
                yield l, f


def _flow_rows_of(frows, student_id: str):
    return [(l, f) for l, f in frows if student_id in f.members]


def overview(lessons, sessions, class_name: str, roster: list[dict], flows: dict | None = None) -> dict:
    rows = list(_rows(lessons, sessions, class_name))
    frows = list(_flow_rows(lessons, flows, class_name))
    out = []
    for st in roster:
        mine = [(l, s) for l, s in rows if st["id"] in s.members]
        fmine = [(l, f) for l, f in frows if st["id"] in f.members]
        fsc = [ability_report.scores(f, l.closed) for l, f in fmine if ability_report.counts(f, l.closed)]
        last = max([x[0] for x in mine + fmine], key=lambda l: l.started, default=None)
        scored = [final_scores(s, l.closed) for l, s in mine]
        mis = sorted({m for _, s in mine for m in misconceptions_of(s)} |
                     {m for _, f in _flow_rows_of(frows, st["id"]) for m in flow_misconceptions(f)})
        trend = [_score01(sc) for sc in scored]
        out.append({
            "id": st["id"], "name": st["name"], "active": st["active"], "lessons": len(mine) + len(fmine),
            "abilities": {a["id"]: a["class"] for a in ability_report.table({"": fsc})["items"]} if fsc else {},
            "aspects": [_avg([sc[i] for sc in scored]) for i in range(len(RUBRIC))],
            "finished": sum(s.state in FINISHED for _, s in mine),
            "hints": _avg([s.hints_used for _, s in mine]),
            "misconceptions": [{"id": m, "label": MISCONCEPTIONS.get(m, m)} for m in mis],
            "trend": [round(x, 2) if x is not None else None for x in trend],
            "last": _date(last) if last else None,
            "last_level": brains.level_tag(last.level)["level_label"] if last else None,
        })
    unassigned = sum(1 for _, s in rows if not s.members) + sum(1 for _, f in frows if not f.members)
    every = [ability_report.scores(f, l.closed) for l, f in frows if ability_report.counts(f, l.closed)]
    return {"class_name": class_name, "aspects": RUBRIC, "students": out, "unassigned_sessions": unassigned,
            "sessions": len(rows) + len(frows),
            "abilities": [{"id": a["id"], "title": a["title"]} for a in ability_report.table({"": every})["items"]]}


def detail(lessons, sessions, class_name: str, roster: list[dict], student_id: str, flows: dict | None = None) -> dict | None:
    st = next((x for x in roster if x["id"] == student_id), None)
    if not st:
        return None
    names = {x["id"]: x["name"] for x in roster}
    exs = content.exercises()
    items = []
    for l, s in _rows(lessons, sessions, class_name):
        if student_id not in s.members:
            continue
        sc = final_scores(s, l.closed)
        items.append({
            "lesson": l.id, "session": s.id, "date": _date(l), **brains.level_tag(l.level),
            "number": int(s.exercise_id.split("-")[-1]), "title": exs["exercises"][s.exercise_id]["title"],
            "group": s.label, "partners": [names.get(m, "?") for m in s.members if m != student_id],
            "stage": STATE_LABEL[s.state], "finished": s.state in FINISHED,
            "scores": sc, "confirmed": s.teacher_scores is not None, "total": total(sc, s, l.deduction)["total"],
            "hints": s.hints_used,
            "misconceptions": [{"id": m, "label": MISCONCEPTIONS.get(m, m)} for m in misconceptions_of(s)],
            "teacher_note": s.teacher_note,
        })
    mastery = []
    for cid, card in exs["knowledge_cards"].items():
        which = card.get("aspects") or list(range(len(RUBRIC)))            # round 2, 6.1: each card its own aspects
        vals = [_score01([x for k, x in enumerate(i["scores"]) if k in which]) for i in items
                if cid in exs["exercises"][f'EX-{i["number"]:02d}']["cards"]]
        mastery.append({"id": cid, "title": card["title"], "value": _avg(vals), "sessions": len([v for v in vals if v is not None])})
    # docs/23, stage 10: the inquiry lessons, by abilities, and a mastery per ability
    inquiry, fsc = [], []
    for l, f in _flow_rows(lessons, flows, class_name):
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
                        "misconceptions": [{"id": m, "label": MISCONCEPTIONS.get(m, m)} for m in flow_misconceptions(f)]})
    return {"student": st, "aspects": RUBRIC, "sessions": items, "mastery": mastery,
            "inquiry": inquiry, "ability_mastery": ability_report.mastery(fsc),
            "averages": [_avg([i["scores"][k] for i in items]) for k in range(len(RUBRIC))]}
