"""docs/23, stage 10, package C: the abilities of inquiry lessons in the reports, and the personal summary.

The class report averages each ability over the inquiry groups, with a row per student; the student report
lists each inquiry lesson with its abilities and a mastery per ability; the coordinator's trend counts inquiry
groups that finished, with their abilities. At the end of an inquiry exercise the group gets a personal
summary from its own abilities: a behavior shown for the first time comes first. No text reveals an answer.
"""
from fastapi.testclient import TestClient

from lab import abilities, ability_report, content
from lab import app as appmod
from lab import brains


def _class(t, name, names):
    return [s["id"] for s in t.post("/api/teacher/roster", json={"class_name": name, "names": names}).json()["students"]]


def _group(t, name, members, label, scores=None, ended="done", **kw):
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EXP-1", "setup_ack": True, "class_name": name, **kw}).json()
    fid = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": label,
                                                        "members": members}).json()["id"]
    f = appmod.FLOWS[fid]
    f.rec["ended"] = ended
    if scores is not None:
        ids = [a["id"] for a in abilities.suggest(f)]
        f.rec["teacher_abilities"] = {"scores": dict(zip(ids, scores)), "note": "", "locked": False, "at": 0}
    return live["lesson"]["id"], f


def test_the_class_report_has_the_abilities_per_student():
    t = TestClient(appmod.app)
    ids = _class(t, "י׳ חקר1", ["אורי", "בת־אל", "גיל"])
    _, f1 = _group(t, "י׳ חקר1", ids[:2], "קבוצה 1", [2, 2, 1, 0])
    _, f2 = _group(t, "י׳ חקר1", ids[2:], "קבוצה 2", [0, 2, 1, 2])
    rep = t.get("/api/teacher/class", params={"name": "י׳ חקר1"}).json()
    ab = rep["abilities"]
    first = ab["items"][0]
    assert len(ab["items"]) == 4 and first["title"] == abilities.texts()[first["id"]]["title"]
    assert first["class"] == 1.0 and first["groups"] == 2
    rows = {r["label"]: r["values"] for r in ab["rows"]}
    assert set(rows) == {"אורי", "בת־אל", "גיל"} and rows["אורי"][first["id"]] == 2
    for f in (f1, f2):
        appmod.FLOWS.pop(f.id, None)


def test_a_group_still_working_does_not_count_until_the_lesson_ends():
    t = TestClient(appmod.app)
    lid, f = _group(t, "י׳ חקר2", [], "קבוצה פתוחה", ended=None)
    assert t.get("/api/teacher/class", params={"name": "י׳ חקר2"}).json()["abilities"]["rows"] == []
    t.post(f"/api/teacher/lessons/{lid}/close_all")
    appmod.LESSONS[lid].closed = True
    rows = t.get("/api/teacher/class", params={"name": "י׳ חקר2"}).json()["abilities"]["rows"]
    assert rows and all(v is not None for v in rows[0]["values"].values())   # closed: unreached abilities are 0
    appmod.FLOWS.pop(f.id, None)


def test_the_student_report_lists_the_inquiry_lessons():
    t = TestClient(appmod.app)
    ids = _class(t, "י׳ חקר3", ["דנה", "הדר"])
    _, f = _group(t, "י׳ חקר3", ids, "קבוצה ד", [2, 1, 2, 2], level="G10")
    d = t.get(f"/api/teacher/students/{ids[0]}", params={"class_name": "י׳ חקר3"}).json()
    one = d["inquiry"][0]
    assert one["partners"] == ["הדר"] and one["total"] == 7 and one["out_of"] == 8 and one["confirmed"]
    assert one["level_label"] == brains.level("G10")["label"]
    assert [m["value"] for m in d["ability_mastery"]] == [1.0, 0.5, 1.0, 1.0]
    ov = t.get("/api/teacher/students", params={"class_name": "י׳ חקר3"}).json()
    st = next(s for s in ov["students"] if s["id"] == ids[0])
    assert st["lessons"] == 1 and len(st["abilities"]) == 4 and len(ov["abilities"]) == 4
    appmod.FLOWS.pop(f.id, None)


def test_the_personal_summary_puts_a_new_behavior_first():
    t = TestClient(appmod.app)
    ids = _class(t, "י׳ חקר4", ["זיו", "חן"])
    _, before = _group(t, "י׳ חקר4", ids, "קבוצה ז", [1, 1, 1, 1])
    _, now = _group(t, "י׳ חקר4", ids, "קבוצה ז", [2, 1, 1, 0])
    first = abilities.suggest(now)[0]["id"]
    weakest = abilities.suggest(now)[3]["id"]
    assert now.rec["prior"] and now.rec["prior"][first] == 1
    s = now.student_view()["summary"]
    assert s["did_well"].startswith("בפעם הראשונה") and abilities.texts()[first]["well"] in s["did_well"]
    assert s["improve"] == abilities.texts()[weakest]["next"] and s["reflect_question"].endswith("?")
    assert s["new"] == [abilities.texts()[first]["title"]]
    working = ability_report.personal(type("F", (), {"rec": {"ended": None}})())
    assert working is None                                                    # no summary before the end
    for f in (before, now):
        appmod.FLOWS.pop(f.id, None)


def test_the_trend_counts_inquiry_groups():
    lessons = []
    t = TestClient(appmod.app)
    lid, f = _group(t, "י׳ חקר5", [], "ק", [2, 2, 2, 1], date="2026-10-01")
    lessons.append(appmod.LESSONS[lid])
    from lab import classview
    rows = classview.trend(lessons, appmod.SESSIONS, flows=appmod.FLOWS)
    row = rows[0]
    assert row["lessons"][0]["average"] == 7 and row["lessons"][0]["groups"] == 1 and row["aspects"] is None
    assert len(row["abilities"]) == 4 and row["abilities"][3]["average"] == 1
    appmod.FLOWS.pop(f.id, None)


def test_the_summary_texts_are_plural_and_reveal_nothing():
    leaks = [w for v in content.answer_key().values() for w in v.get("leak_terms", [])] + \
        [w for h in brains.knowledge()["hypotheses"].values() for w in h.get("leak_terms", [])]
    for aid, t in abilities.texts().items():
        assert t.get("well") and t.get("next") and t["ask"].endswith("?"), aid
        for text in (t["well"], t["next"], t["ask"]):
            assert not [w for w in leaks if w and w in text], (aid, text)
