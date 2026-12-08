"""Stage 8: class over time, from the inquiry groups of the class's lessons."""
from lab import classview, content, demo
from lab.flow import FlowSession
from lab.flow.teacher import STUCK_S
from lab.ingest import load_all
from lab.lessons import Lesson

RECS = load_all(content.DATA)


def _lesson(cls, start, closed=True):
    l = Lesson("EXP-1", clock=lambda: start, class_name=cls, date="2026-11-01")
    l.closed = closed
    return l


def _group(l, label, start, run, flows):
    c = demo.Clock(start)
    f = FlowSession("EXP-1", label=label, lesson_id=l.id, clock=c, recordings=RECS)
    run(f, c)
    l.session_ids.append(f.id)
    flows[f.id] = f
    return f


def test_class_view_aggregates():
    flows = {}
    a, b = _lesson("י׳1", 1_000_000), _lesson("י׳1", 2_000_000)
    other = _lesson("י׳3", 1_500_000)
    _group(a, "קבוצה א", 1_000_000, demo.inq_command, flows)
    _group(a, "קבוצה ב", 1_000_000, demo.inq_strong, flows)
    _group(b, "קבוצה א", 2_000_000, demo.inq_strong, flows)
    _group(other, "קבוצה א", 1_500_000, demo.inq_command, flows)
    d = classview.build([a, b, other], flows, "י׳1", None, now=3_000_000)
    assert [l["id"] for l in d["lessons"]] == [a.id, b.id]
    m = next(m for m in d["misconceptions"] if m["id"] == "M-05")
    assert m["groups"] == 1 and [t["share"] for t in m["trend"]] == [0.5, 0.0] and m["direction"] == "down"
    assert d["threshold_s"] == STUCK_S and d["stages"] and all(s["max_s"] < 2000 for s in d["stages"] if s["max_s"])
    assert sum(s["hints"] for s in d["stages"]) == 1                     # the one hint of the command group
    test = next(s for s in d["stages"] if s["state"] == "test")
    assert test["stuck"] == 1                                            # the command group stuck in "test"
    assert {r["label"] for r in d["abilities"]["rows"]} == {"קבוצה א", "קבוצה ב"}     # no class list: by group
    # period filter
    assert len(classview.build([a, b], flows, "י׳1", 7, now=2_000_000 + 86400)["lessons"]) == 1


def test_class_names_and_planned_excluded():
    l1, l2 = _lesson("י׳1", 0), _lesson("", 0)
    planned = _lesson("י׳1", 0); planned.planned = True
    names = classview.class_names([l1, l2])
    assert [(n["name"], n["lessons"]) for n in names] == [("י׳1", 1), (classview.NO_CLASS, 1)] and all(n["years"] for n in names)
    assert classview.build([planned], {}, "י׳1", None)["lessons"] == []
