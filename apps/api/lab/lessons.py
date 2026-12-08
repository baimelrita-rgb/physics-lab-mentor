"""Lessons: what the teacher opens for a class, and the live view of its inquiry groups (docs/23).

A lesson holds its settings and the ids of its groups. Each group is an inquiry session of the flow
skeleton (lab/flow); the live view is the groups' cards, the alerts and the class's misconceptions.
"""
from __future__ import annotations

import random
import time
import uuid
from dataclasses import dataclass, field

from . import brains

HINT_QUOTA = 3
# Brain 1 is the single source of misconceptions (content/brains/knowledge.yaml).
MISCONCEPTIONS = {m: v["short"] for m, v in brains.knowledge()["misconceptions"].items()}
URGENCY = {"hazard": -4, "distress": -3, "struggling": -1, "safety": -2, "hand": -1, "stuck": 0, "approve": -1, "problem": 0}


@dataclass
class Lesson:
    exercise_id: str
    clock: callable = time.time
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    code: str = field(default_factory=lambda: f"{random.randint(0, 999999):06d}")
    started: float = 0.0
    session_ids: list[str] = field(default_factory=list)
    closed: bool = False
    owner: str = ""             # teacher username; "" = demo mode
    # Lesson prep (UI doc: teacher screens, lesson prep wizard).
    class_name: str = ""
    date: str = ""
    stations: int = 1
    hint_quota: int = HINT_QUOTA
    allow_ask: bool = True
    deduction: str = "none"     # kept for lessons saved before docs/23; inquiry grades are by ability
    planned: bool = False       # saved for later; stations cannot join until the teacher opens it
    closed_at: float = 0.0      # when the lesson ended (by the teacher or automatically)
    tenant_id: str = "default"  # school / network (MVP package 4); the teacher's tenant
    pace_limit: int = -1        # kept for lessons saved before docs/23
    safety_briefing: bool | None = None  # None: by the exercise's source. Groups confirm the station's safety briefing before they start (U7)
    simple_view: bool = False     # simple display for every group (plan U3)
    level: str = ""               # docs/19: syllabus level (content/brains/syllabus.yaml); "" = the default level
    station_check: bool = False   # kept for lessons saved before docs/23
    run_speed: float = 1.0        # how fast the simulated run goes (1 = real time)
    scaffolds: dict = field(default_factory=dict)   # the teacher's scaffold override for every group
    modules: dict = field(default_factory=dict)     # docs/21 section 15: what the lesson turns on (content/modules.yaml)
    extended_s: float = 0.0       # extra time the teacher gave before the automatic close
    handoff_note: str = ""        # a note for the regular teacher, written by a substitute (plan U9)
    handoff_by: str = ""
    warned_at: float = 0.0        # "5 minutes left" was sent to the tablets (round 2, 4.3)
    share: str = "note"           # round 3: what students see after the grade is confirmed: note | grade | none
    snapshots: list = field(default_factory=list)   # reasoning picked for class discussion (shown without names)

    def __post_init__(self):
        self.started = self.clock()


def exercise_header(exercise_id: str) -> dict:
    from .flow import exercise
    try:
        fx = exercise(exercise_id)
    except Exception:                               # an exercise that left the content: the lesson still opens
        return {"title": exercise_id, "subtitle": "", "status": "draft"}
    return {"title": fx["title"], "subtitle": fx.get("subtitle", ""), "status": fx.get("status", "draft")}


def live(lesson: Lesson, flows: dict) -> dict:
    """The live lesson: a card per group (cards keep their place, so a button never moves under the teacher's
    finger), the alerts most urgent first, and how many groups showed each misconception."""
    from .flow import teacher as ft
    fs = [flows[i] for i in lesson.session_ids if i in flows]
    cards = [ft.card(f, i + 1) for i, f in enumerate(fs)]
    counts: dict[str, int] = {}
    for f in fs:
        for m in ft.misconceptions(f):
            counts[m] = counts.get(m, 0) + 1
    ex = exercise_header(lesson.exercise_id)
    return {
        "snapshots": lesson.snapshots,
        "working": sum(1 for f in fs if not f.rec["ended"]),
        "lesson": {"id": lesson.id, "note": lesson.handoff_note, "code": lesson.code, "exercise_id": lesson.exercise_id,
                   "title": ex["title"], "subtitle": ex["subtitle"], "status": ex["status"],
                   "elapsed": int((lesson.closed_at or lesson.clock()) - lesson.started),
                   "warned": bool(lesson.warned_at), "note_by": lesson.handoff_by, "share": lesson.share,
                   "closed": lesson.closed, "kind": "inquiry", "class_name": lesson.class_name},
        "cards": cards,
        "attention": [c["id"] for c in sorted(cards, key=lambda c: (c["urgency"], c["index"])) if c["urgency"] <= 1],
        "alerts": sorted((dict(a, station=c["label"], session=c["id"]) for c in cards for a in c["alerts"]),
                         key=lambda a: URGENCY.get(a["kind"], 2)),
        "misconceptions": sorted(({"id": m, "label": MISCONCEPTIONS.get(m, m), "count": n} for m, n in counts.items()),
                                 key=lambda x: -x["count"]),
        "steps": ft.phase_titles(lesson.exercise_id),
    }


def attention(lesson: Lesson, flows: dict) -> dict:
    """Groups that need the teacher now, for the live-lesson badge in the header (UI plan, item 10)."""
    if lesson.closed or lesson.planned:
        return {"attention": 0, "safety": 0}
    from .flow import teacher as ft
    cards = [ft.card(flows[i], 0) for i in lesson.session_ids if i in flows]
    return {"attention": sum(1 for c in cards if c["urgency"] <= 1),
            "safety": sum(1 for c in cards if any(a["kind"] in ("hazard", "safety") for a in c["alerts"]))}


def title(exercise_id: str) -> str:
    return exercise_header(exercise_id)["title"]

