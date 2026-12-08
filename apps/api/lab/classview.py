"""Class over time (UI doc · teacher screens · "class over time").

Built only from the groups the teacher already has (inquiry sessions of the flow skeleton): no extra storage.
- abilities: per student (or group) and per inquiry ability, the average over the period (0–2)
- misconceptions: how many groups showed each one, and the share per lesson (trend)
- stages: time spent per phase, and how often it crossed the "stuck" threshold
"""
from __future__ import annotations

import statistics as st
import time

from . import ability_report, brains
from .content import exercise_number
from .lessons import MISCONCEPTIONS, Lesson

NO_CLASS = "ללא כיתה"


def school_year(lesson: Lesson) -> str:
    """"2026/27": the school year starts on September 1st. Uses the lesson's date, else when it started."""
    import datetime
    try:
        d = datetime.date.fromisoformat(lesson.date[:10]) if lesson.date else datetime.date.fromtimestamp(lesson.started)
    except ValueError:
        d = datetime.date.fromtimestamp(lesson.started)
    y = d.year if d.month >= 9 else d.year - 1
    return f"{y}/{str(y + 1)[2:]}"


def class_names(lessons: list[Lesson]) -> list[dict]:
    out: dict[str, int] = {}
    years: dict[str, set] = {}
    for l in lessons:
        n = l.class_name or NO_CLASS
        out[n] = out.get(n, 0) + 1
        years.setdefault(n, set()).add(school_year(l))
    lv = {k: last_level(lessons, k) for k in out}
    return [{"name": k, "lessons": v, "years": sorted(years[k], reverse=True),
             "level": lv[k]["level"], "level_label": lv[k]["level_label"]}
            for k, v in sorted(out.items(), key=lambda x: (x[0] == NO_CLASS, x[0]))]


def trend(lessons: list[Lesson], flows: dict, year: str | None = None, teacher_name=lambda owner: owner) -> list[dict]:
    """For the coordinator (plan A7, round 2 6.2): per teacher, class and school year, how the average grade
    (the inquiry abilities) moved from lesson to lesson, over every teacher of the school. Only groups that
    finished count (an unfinished group is not a 0). Names of groups and students never appear here."""
    out: dict[tuple[str, str, str, str], list[dict]] = {}
    for l in sorted((x for x in lessons if not x.planned), key=lambda x: x.started):
        y = school_year(l)
        if year and y != year:
            continue
        done = [f for f in (flows.get(i) for i in l.session_ids) if f and f.rec.get("ended")]
        if not done:
            continue
        fsc = [ability_report.scores(f, closed=True) for f in done]
        totals = [sum(v or 0 for v in sc.values()) for sc in fsc]
        ab = ability_report.table({"": fsc})["items"]
        # docs/20, B4: a row per level, so a class that changed level is not averaged across it
        out.setdefault((teacher_name(l.owner), l.class_name or NO_CLASS, y, l.level if l.level in brains.level_ids() else ""),
                       []).append(
            {"date": l.date or "", "exercise": _title(l.exercise_id), "groups": len(done),
             "joined": len(l.session_ids), "average": round(sum(totals) / len(totals), 1),
             "abilities": {a["id"]: a["class"] for a in ab}})
    return [{"teacher": t, "class_name": c, "year": y, **brains.level_tag(lv), "lessons": v,
             "abilities": _mean_abilities([x["abilities"] for x in v]),
             "change": round(v[-1]["average"] - v[0]["average"], 1) if len(v) > 1 else None}
            for (t, c, y, lv), v in sorted(out.items())]


def _mean_abilities(rows: list[dict]) -> list[dict]:
    """Per ability met in the row's inquiry lessons: its title and the average over them (0–2)."""
    ids: list[str] = []
    for r in rows:
        ids += [a for a in r if a not in ids]
    out = []
    for a in ids:
        xs = [r[a] for r in rows if r.get(a) is not None]
        out.append({"id": a, "title": ability_report._title(a), "average": round(sum(xs) / len(xs), 1) if xs else None})
    return out


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 2) if xs else None


def _title(xid: str) -> str:
    from .lessons import title
    return title(xid)


def _levels(chosen: list[Lesson]) -> dict:
    """docs/20, B3: the class level is the level of its last lesson; a period with more than one level says so,
    since the averages then mix levels."""
    tags = [brains.level_tag(l.level) for l in chosen]
    last = next((t for t in reversed(tags) if t["level"]), brains.level_tag(""))
    return {"level": last["level"], "level_label": last["level_label"],
            "mixed_levels": [t["level_label"] for t in {t["level"]: t for t in tags if t["level"]}.values()]
            if len({t["level"] for t in tags if t["level"]}) > 1 else []}


def last_level(lessons: list[Lesson], class_name: str) -> dict:
    """The level of a class's last lesson (docs/20, B3): what prep preselects for the next lesson."""
    mine = sorted([l for l in lessons if (l.class_name or NO_CLASS) == class_name and not l.planned], key=lambda l: l.started)
    return _levels(mine)




def build(lessons: list[Lesson], flows: dict, class_name: str, days: int | None,
          now: float | None = None, year: str | None = None, names: dict[str, str] | None = None) -> dict:
    now = now if now is not None else time.time()
    since = now - days * 86400 if days else 0
    chosen = sorted([l for l in lessons if (l.class_name or NO_CLASS) == class_name and l.started >= since
                     and not l.planned and (not year or school_year(l) == year)], key=lambda l: l.started)
    fl = [(l, f) for l in chosen for f in (flows.get(i) for i in l.session_ids) if f]

    # ---------- misconceptions ----------
    from .flow.teacher import misconceptions as flow_misconceptions
    units = [(l, f.label.strip(), flow_misconceptions(f)) for l, f in fl]
    per_lesson = [(l, [u for u in units if u[0] is l]) for l in chosen]
    mis = []
    for code, label in MISCONCEPTIONS.items():
        hit_groups = {g for _, g, ms in units if code in ms}
        trend = [{"lesson": l.id, "date": l.date or time.strftime("%Y-%m-%d", time.localtime(l.started)),
                  "share": round(sum(code in ms for _, _, ms in items) / len(items), 2) if items else None}
                 for l, items in per_lesson]
        shares = [t["share"] for t in trend if t["share"] is not None]
        direction = None
        if len(shares) >= 2:
            half = len(shares) // 2
            a, b = st.mean(shares[:half]), st.mean(shares[half:])
            direction = "down" if b < a - 0.05 else "up" if b > a + 0.05 else "flat"
        if hit_groups:
            mis.append({"id": code, "label": label, "groups": len(hit_groups), "group_names": sorted(hit_groups),
                        "sessions": sum(code in ms for _, _, ms in units), "trend": trend,
                        "direction": direction})
    mis.sort(key=lambda m: -m["groups"])

    # ---------- stages ----------
    # The phases in the order of the skeleton, with the same threshold as the live "stuck" alert. For a closed
    # lesson the clock stops at the group's last action, not at "now".
    from .flow.session import PHASES
    from .flow.teacher import STUCK_S, phase_durations
    durs, titles, hints = [], {}, {}
    for l, f in fl:
        last = max((e["at"] for e in f.rec["log"]), default=now)
        durs.append(phase_durations(f, last if l.closed else now))
        for k in durs[-1]:
            titles.setdefault(k, f.phase_cfg(k).get("title", k))
        for e in f.rec["log"]:
            if e["type"] == "hint":
                hints[e.get("phase")] = hints.get(e.get("phase"), 0) + 1
    stages = []
    for k in sorted(titles, key=lambda k: PHASES.index(k) if k in PHASES else len(PHASES)):
        xs = [d[k] for d in durs if k in d]
        stages.append({"state": k, "label": titles[k], "sessions": len(xs),
                       "median_s": round(st.median(xs)) if xs else None, "max_s": round(max(xs)) if xs else None,
                       "stuck": sum(x > STUCK_S for x in xs), "hints": hints.get(k, 0)})

    # ---------- abilities (docs/23, stage 10) ----------
    # A row per student when the class list is known (group names change every lesson); a group whose students
    # were not marked keeps a row under its own name. An average per ability.
    abil: dict[str, list[dict]] = {}
    abil_groups: list[dict] = []
    for l, f in fl:
        if not ability_report.counts(f, l.closed):
            continue
        sc = ability_report.scores(f, l.closed)
        abil_groups.append(sc)
        known = [names[m] for m in f.members if names and m in names]
        for key in known or [f"{f.label.strip() or 'קבוצה'} (בלי שמות)" if names else (f.label.strip() or "קבוצה")]:
            abil.setdefault(key, []).append(sc)

    return {
        "class_name": class_name, "days": days, "threshold_s": STUCK_S,
        "abilities": ability_report.table(abil, abil_groups),
        "lessons": [{"id": l.id, "date": l.date or time.strftime("%Y-%m-%d", time.localtime(l.started)),
                     "exercise": _title(l.exercise_id), "number": exercise_number(l.exercise_id),
                     "groups": len(l.session_ids), **brains.level_tag(l.level)} for l in chosen],
        **_levels(chosen), "misconceptions": mis, "stages": stages,
    }
