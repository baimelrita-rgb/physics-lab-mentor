"""Class over time (UI doc · teacher screens · "class over time").

Built only from sessions the teacher already has: no extra storage.
- heatmap: group x rubric aspect (average of the confirmed score, else the suggested one)
- misconceptions: how many groups showed each one, and the share per lesson (trend)
- stages: time spent per stage, and how often it crossed the "stuck" threshold
- mastery: per knowledge card, from the rubric of finished sessions of exercises that teach it
Students are identified by the group label they typed when joining ("קבוצה א").
Individual student identity comes with the class roster (later stage).
"""
from __future__ import annotations

import statistics as st
import time

from . import ability_report, brains, content
from .content import exercise_number
from .session import STEPS, Session
from .teacher import MISCONCEPTIONS, RUBRIC, STATE_LABEL, STUCK_SECONDS, Lesson, misconceptions_of, rubric

FINISHED = {"RECHECK", "EXIT", "CLOSED"}
TIMED = ["THEORY", "PREDICT", "OBSERVE", "HYPOTHESIZE", "EVIDENCE", "REASON", "RECHECK", "EXIT"]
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


def trend(lessons: list[Lesson], sessions: dict[str, Session], year: str | None = None,
          teacher_name=lambda owner: owner, flows: dict | None = None) -> list[dict]:
    """For the coordinator (plan A7, round 2 6.2): per teacher, class and school year, how the average grade
    and each rubric aspect moved from lesson to lesson, over every teacher of the school. Only groups that
    finished count (an unfinished group is not a 0). Names of groups and students never appear here."""
    from .teacher import rubric
    from .grading import total
    out: dict[tuple[str, str, str, str], list[dict]] = {}
    for l in sorted((x for x in lessons if not x.planned), key=lambda x: x.started):
        y = school_year(l)
        if year and y != year:
            continue
        done = [s for s in (sessions.get(i) for i in l.session_ids) if s and s.state in FINISHED]
        # docs/23, stage 10: inquiry groups that finished, by their abilities (also out of 8)
        fdone = [f for f in ((flows or {}).get(i) for i in l.session_ids) if f and f.rec.get("ended")]
        if not done and not fdone:
            continue
        scores = [s.teacher_scores or [x or 0 for x in rubric(s)] for s in done]
        totals = [total(sc, s, l.deduction)["total"] for sc, s in zip(scores, done)]
        fsc = [ability_report.scores(f, closed=True) for f in fdone]
        totals += [sum(v or 0 for v in sc.values()) for sc in fsc]
        ab = ability_report.table({"": fsc})["items"] if fsc else []
        ex = content.exercises()["exercises"].get(l.exercise_id, {})
        # docs/20, B4: a row per level, so a class that changed level is not averaged across it
        out.setdefault((teacher_name(l.owner), l.class_name or NO_CLASS, y, l.level if l.level in brains.level_ids() else ""),
                       []).append(
            {"date": l.date or "", "exercise": ex.get("title", "") or _title(l.exercise_id), "groups": len(done) + len(fdone),
             "joined": len(l.session_ids), "average": round(sum(totals) / len(totals), 1),
             "aspects": [round(sum(sc[i] for sc in scores) / len(scores), 1) for i in range(len(RUBRIC))] if scores else None,
             "abilities": {a["id"]: a["class"] for a in ab}})
    return [{"teacher": t, "class_name": c, "year": y, **brains.level_tag(lv), "lessons": v,
             "aspects": _mean_aspects([x["aspects"] for x in v if x["aspects"]]),
             "abilities": _mean_abilities([x["abilities"] for x in v]),
             "change": round(v[-1]["average"] - v[0]["average"], 1) if len(v) > 1 else None}
            for (t, c, y, lv), v in sorted(out.items())]


def _mean_aspects(rows: list[list[float]]) -> list[float] | None:
    return [round(sum(r[i] for r in rows) / len(rows), 1) for i in range(len(RUBRIC))] if rows else None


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


def stage_durations(s: Session, now: float) -> dict[str, float]:
    """Seconds spent in each state, from the session's own event log."""
    out: dict[str, float] = {}
    entered, state = None, None
    for e in s.events:
        if e["type"] == "session.opened":
            entered, state = e["at"], "THEORY"
        elif e["type"] == "state.changed" and entered is not None:
            out[state] = out.get(state, 0) + e["at"] - entered
            entered, state = e["at"], e["to"]
    if entered is not None and state != "CLOSED":
        out[state] = out.get(state, 0) + max(0.0, now - entered)
    return out


def final_scores(s: Session, closed: bool = False) -> list[int | None]:
    """Confirmed scores, else the suggested ones. Once the lesson is closed, an aspect the
    group never reached counts as 0 (it is no longer "not judged yet")."""
    sc = s.teacher_scores or rubric(s)
    return [0 if (x is None and closed) else x for x in sc]


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 2) if xs else None


def _title(xid: str) -> str:
    """A lesson's exercise title: a recording exercise or an inquiry exercise (docs/23)."""
    old = content.exercises()["exercises"].get(xid)
    if old:
        return old["title"]
    from .flow import exercise
    try:
        return exercise(xid)["title"]
    except Exception:
        return xid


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


def build(lessons: list[Lesson], sessions: dict[str, Session], class_name: str, days: int | None,
          now: float | None = None, year: str | None = None, names: dict[str, str] | None = None,
          flows: dict | None = None) -> dict:
    now = now if now is not None else time.time()
    since = now - days * 86400 if days else 0
    chosen = sorted([l for l in lessons if (l.class_name or NO_CLASS) == class_name and l.started >= since
                     and not l.planned and (not year or school_year(l) == year)], key=lambda l: l.started)
    exs = content.exercises()
    ss: list[tuple[Lesson, Session]] = [(l, sessions[i]) for l in chosen for i in l.session_ids if i in sessions]

    # ---------- heatmap ----------
    # Round 2, 6.1: a row per student when the class list is known (group names change every lesson);
    # a group whose students were not marked keeps a row under its own name.
    groups: dict[str, list[Session]] = {}
    closed_of = {s.id: l.closed for l, s in ss}
    for _, s in ss:
        known = [names[m] for m in s.members if names and m in names]
        for key in known or [f"{s.label.strip() or 'עמדה'} (בלי שמות)" if names else (s.label.strip() or "עמדה")]:
            groups.setdefault(key, []).append(s)
    heat = []
    for label, items in sorted(groups.items()):
        scored = [final_scores(s, closed_of[s.id]) for s in items]
        aspects = [_avg([sc[i] for sc in scored]) for i in range(len(RUBRIC))]
        heat.append({"label": label, "sessions": len(items), "finished": sum(s.state in FINISHED for s in items),
                     "aspects": aspects, "hints": _avg([s.hints_used for s in items]),
                     "confirmed": sum(s.teacher_scores is not None for s in items)})

    # ---------- misconceptions ----------
    # every group of the period, recording or inquiry (docs/23, stage 10), with its misconceptions
    from .flow.teacher import misconceptions as flow_misconceptions
    units = [(l, s.label.strip(), misconceptions_of(s)) for l, s in ss] + \
        [(l, f.label.strip(), flow_misconceptions(f)) for l in chosen
         for f in ((flows or {}).get(i) for i in l.session_ids) if f]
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
    # For a closed lesson the clock stops at the session's last action, not at "now".
    durs = [stage_durations(s, max((e["at"] for e in s.events), default=now) if l.closed else now) for l, s in ss]
    hint_states: dict[str, int] = {}
    for _, s in ss:
        for e in s.events:
            if e["type"] == "hint.given":
                hint_states[e["state"]] = hint_states.get(e["state"], 0) + 1
    stages = []
    for state in TIMED:
        xs = [d[state] for d in durs if state in d]
        stages.append({"state": state, "label": STATE_LABEL[state], "sessions": len(xs),
                       "median_s": round(st.median(xs)) if xs else None, "max_s": round(max(xs)) if xs else None,
                       "stuck": sum(x > STUCK_SECONDS for x in xs), "hints": hint_states.get(state, 0)})

    # inquiry groups (docs/23, stage 10): their phases, by the order of the skeleton; the same threshold as
    # the live "stuck" alert. A phase title shared with a recording stage is marked, so the rows stay apart.
    from .flow.session import PHASES
    from .flow.teacher import STUCK_S, phase_durations
    fl = [(l, f) for l in chosen for f in ((flows or {}).get(i) for i in l.session_ids) if f]
    fdurs, ftitles, fhints = [], {}, {}
    for l, f in fl:
        last = max((e["at"] for e in f.rec["log"]), default=now)
        fdurs.append(phase_durations(f, last if l.closed else now))
        for k in fdurs[-1]:
            ftitles.setdefault(k, f.phase_cfg(k).get("title", k))
        for e in f.rec["log"]:
            if e["type"] == "hint":
                fhints[e.get("phase")] = fhints.get(e.get("phase"), 0) + 1
    old_labels = {x["label"] for x in stages if x["sessions"]}
    for k in sorted(ftitles, key=lambda k: PHASES.index(k) if k in PHASES else len(PHASES)):
        xs = [d[k] for d in fdurs if k in d]
        label = ftitles[k] + (" (חקר)" if ftitles[k] in old_labels else "")
        stages.append({"state": "flow:" + k, "label": label, "sessions": len(xs),
                       "median_s": round(st.median(xs)) if xs else None, "max_s": round(max(xs)) if xs else None,
                       "stuck": sum(x > STUCK_S for x in xs), "hints": fhints.get(k, 0)})

    # ---------- mastery per knowledge card ----------
    cards = exs["knowledge_cards"]
    mastery = []
    for cid, card in cards.items():
        which = card.get("aspects") or list(range(len(RUBRIC)))

        def score(s: Session, which=which):
            sc = [x for i, x in enumerate(final_scores(s, closed_of[s.id])) if x is not None and i in which]
            return sum(sc) / (2 * len(sc)) if sc else None
        rel = [s for _, s in ss if cid in exs["exercises"][s.exercise_id]["cards"]
               and (s.state in FINISHED or s.teacher_scores is not None or closed_of[s.id])]
        by_group = {label: _avg([score(s) for s in items if s in rel]) for label, items in groups.items()}
        mastery.append({"id": cid, "title": card["title"], "class": _avg([score(s) for s in rel]),
                        "sessions": len(rel), "groups": by_group})

    # ---------- abilities of the inquiry lessons (docs/23, stage 10) ----------
    # A row per student when the class list is known, as in the heatmap; an average per ability.
    abil: dict[str, list[dict]] = {}
    abil_groups: list[dict] = []
    for l in chosen:
        for f in ((flows or {}).get(i) for i in l.session_ids):
            if not f or not ability_report.counts(f, l.closed):
                continue
            sc = ability_report.scores(f, l.closed)
            abil_groups.append(sc)
            known = [names[m] for m in f.members if names and m in names]
            for key in known or [f"{f.label.strip() or 'קבוצה'} (בלי שמות)" if names else (f.label.strip() or "קבוצה")]:
                abil.setdefault(key, []).append(sc)

    return {
        "class_name": class_name, "days": days, "threshold_s": STUCK_SECONDS,
        "abilities": ability_report.table(abil, abil_groups),
        "lessons": [{"id": l.id, "date": l.date or time.strftime("%Y-%m-%d", time.localtime(l.started)),
                     "exercise": _title(l.exercise_id), "number": exercise_number(l.exercise_id),
                     "groups": len(l.session_ids), **brains.level_tag(l.level)} for l in chosen],
        **_levels(chosen), "aspects": RUBRIC, "heatmap": heat, "misconceptions": mis, "stages": stages, "mastery": mastery,
        "steps": STEPS,
    }
