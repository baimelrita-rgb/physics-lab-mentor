"""The abilities of inquiry exercises over time (docs/23, stage 10, package C).

An inquiry group is graded by the four abilities of its archetype (lab/abilities.py), 0–2 each. Across
lessons a class meets different archetypes, so the reports go by ability, not by position: the class report
has an average per ability and a row per student (or group), the student report has the abilities of each
inquiry lesson and a mastery per ability, and the coordinator's trend adds them per class and level.

The group's personal summary at the end of an inquiry exercise is built from the same scores: what they did
well (first a behavior they showed for the first time), one thing for next time, and a question. Words are
content (content/brains/abilities.yaml); nothing here reveals an answer.
"""
from __future__ import annotations

import statistics as st

from . import abilities


def counts(f, closed: bool = False) -> bool:
    """A group's abilities count once it finished, the teacher confirmed them, or the lesson ended."""
    return bool(f.rec.get("ended") or (f.rec.get("teacher_abilities") or {}).get("scores") or closed)


def scores(f, closed: bool = False) -> dict[str, int | None]:
    """The final score per ability: the teacher's where confirmed, else the suggestion. Once the lesson is
    closed, an ability the group never reached is 0 (no longer "not judged yet")."""
    from .flow.teacher import rubric
    out = {}
    for x in rubric(f)["items"]:
        v = x["confirmed"] if x["confirmed"] is not None else x["score"]
        out[x["id"]] = 0 if (v is None and closed) else v
    return out


def _avg(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(st.mean(xs), 2) if xs else None


def _title(aid: str) -> str:
    return abilities.texts().get(aid, {}).get("title", aid)


def table(rows: dict[str, list[dict[str, int | None]]], groups: list[dict[str, int | None]] | None = None) -> dict:
    """{label: [scores of one group, ...]} -> the abilities met (in order of first appearance), the class
    average per ability and a row per label. `groups`: each group once, for the class average (a group of
    three students is one group, not three); without it, the rows' scores."""
    every = groups if groups is not None else [sc for items in rows.values() for sc in items]
    order: list[str] = []
    for sc in every:
        order += [a for a in sc if a not in order]
    return {
        "items": [{"id": a, "title": _title(a), "levels": abilities.texts().get(a, {}).get("levels", []),
                   "class": _avg([sc.get(a) for sc in every]), "groups": sum(1 for sc in every if a in sc)} for a in order],
        "rows": [{"label": k, "sessions": len(v), "values": {a: _avg([sc.get(a) for sc in v]) for a in order}}
                 for k, v in sorted(rows.items())],
    }


def mastery(all_scores: list[dict[str, int | None]]) -> list[dict]:
    """Per ability, the share of the top score (0–1) and how many inquiry lessons it came from."""
    order: list[str] = []
    for sc in all_scores:
        order += [a for a in sc if a not in order]
    out = []
    for a in order:
        vals = [sc[a] for sc in all_scores if sc.get(a) is not None]
        out.append({"id": a, "title": _title(a), "value": round(sum(vals) / (2 * len(vals)), 2) if vals else None,
                    "sessions": len(vals)})
    return out


def prior_best(flows, members: list[str], before: float) -> dict[str, int]:
    """The best score per ability the members had in inquiry exercises they finished before (the group's
    history, for "new" behaviors). Members in common with any earlier group count."""
    out: dict[str, int] = {}
    mine = set(members or [])
    if not mine:
        return out
    for g in flows:
        if not (mine & set(g.members or [])) or not g.rec.get("ended") or g.created >= before:
            continue
        for a, v in scores(g).items():
            if v is not None:
                out[a] = max(out.get(a, 0), v)
    return out


def personal(f) -> dict | None:
    """The group's personal summary once the exercise ended: did well (a new behavior first), next time,
    and a question. Deterministic, from the group's own abilities."""
    if not f.rec.get("ended"):
        return None
    sc = {a: v for a, v in scores(f).items() if v is not None}
    t = abilities.texts()
    prior = f.rec.get("prior") or {}
    new = [a for a, v in sc.items() if v == 2 and prior and prior.get(a, 0) < 2]
    best = sorted(sc, key=lambda a: -sc[a])
    weak = sorted((a for a in sc if sc[a] < 2), key=lambda a: sc[a])
    from .assessor import texts as assist
    words = assist().get("abilities_summary", {})
    if new:
        did = words.get("new", "בפעם הראשונה: {text}").format(text=t[new[0]]["well"])
    elif best and sc[best[0]] == 2:
        did = t[best[0]]["well"]
    else:
        did = words.get("did_well", "עבדתם צעד אחרי צעד עד הסוף.")
    return {
        "did_well": did,
        "improve": t[weak[0]]["next"] if weak else words.get("improve", ""),
        "reflect_question": t[(weak or best)[0]]["ask"] if (weak or best) else words.get("reflect", ""),
        "new": [_title(a) for a in new],
    }
