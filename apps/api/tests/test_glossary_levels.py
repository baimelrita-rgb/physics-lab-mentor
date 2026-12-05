"""docs/20, wave A (docs/23, stage 10): the glossary in the words of a level.

A term has a definition per level (`by_level`, the same rule as the cards: brains.pick_version) and a level it
is taught from (`from`). The tablet marks only taught terms, in the level's words; "what is ..." answers in
the level's words, and a term not taught yet gets the simplest words with "you will learn it later". No
definition uses a term above its level, and no version reveals an answer.
"""
import copy

from fastapi.testclient import TestClient

from lab import app as appmod
from lab import brains, content, dictionary
from lab.flow import FlowSession
from tests.test_flow import RECS, Clock


def _def(level, term):
    return next(g for g in brains.glossary_for(level) if g["term"] == term)


def test_the_definition_follows_the_level():
    assert _def("G9", "החלקה")["def"].startswith("כמה הציר")                   # the young version
    assert _def("G10", "החלקה")["def"].startswith("ההפרש היחסי")               # the default level: the term's own def
    assert _def("G11-5", "החלקה")["def"].startswith("s = ")                    # 5 units: with the formula
    assert _def("G12-3", "החלקה")["def"] == _def("G11-5", "החלקה")["def"]     # levels are one order, as for the cards
    assert _def("G11-3", "מומנט")["def"] == _def("G10", "מומנט")["def"]        # a young version does not climb past the default


def test_taught_and_what_the_tablet_gets():
    assert not _def("G9", "מהירות סינכרונית")["taught"] and _def("G10", "מהירות סינכרונית")["taught"]
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS, level="G9")
    g = f.student_view()["glossary"]
    assert g and all(set(x) == {"term", "def"} for x in g)                     # no aka, tr or by_level
    assert "מהירות סינכרונית" not in [x["term"] for x in g]
    assert next(x for x in g if x["term"] == "מומנט")["def"].startswith("כמה חזק")
    f.modules["glossary"] = False
    assert f.student_view()["glossary"] == []


def test_what_is_answers_in_the_level_s_words():
    young = dictionary.reply("מה זה החלקה?", "EVIDENCE", [], "G9")["text"]
    old = dictionary.reply("מה זה החלקה?", "EVIDENCE", [], "G11-5")["text"]
    assert "לאט יותר" in young and "n_s" not in young and "n_s" in old
    later = dictionary.reply("מה זה מהירות סינכרונית?", "EVIDENCE", [], "G9")["text"]
    assert "זה מושג שתלמדו בהמשך" in later and "120" not in later
    assert "זה מושג שתלמדו בהמשך" not in dictionary.reply("מה זה מהירות סינכרונית?", "EVIDENCE", [], "G10")["text"]
    f = FlowSession("EXP-1", clock=Clock(), recordings=RECS, level="G11-5")
    f.act("ask", {"text": "מה זה החלקה?"})
    assert "n_s" in f.rec["mentor"]["text"]


def test_a_definition_that_uses_a_term_above_its_level_is_found():
    terms = copy.deepcopy(content.glossary_full())
    assert brains.glossary_problems(terms) == []
    slip = next(g for g in terms if g["term"] == "החלקה")
    slip["by_level"]["G9"]["def"] = "ההפרש בין מהירות סינכרונית למהירות הציר."
    probs = brains.glossary_problems(terms)
    assert any("החלקה" in p and "G9" in p and "מהירות סינכרונית" in p for p in probs)
    slip["from"] = "G99"
    assert any("unknown level G99" in p for p in brains.glossary_problems(terms))


def test_no_version_of_a_definition_reveals_an_answer():
    leaks = [w for v in content.answer_key().values() for w in v.get("leak_terms", [])] + \
        [w for h in brains.knowledge()["hypotheses"].values() for w in h.get("leak_terms", [])]
    for g in content.glossary_full():
        for text in [g["def"], *[v.get("def", "") for v in (g.get("by_level") or {}).values()]]:
            assert not [w for w in leaks if w and w in text], (g["term"], text)


def test_the_old_tablet_gets_the_level_s_words_too():
    t = TestClient(appmod.app)
    live = t.post("/api/teacher/lessons", json={"exercise_id": "EX-01", "setup_ack": True, "level": "G9"}).json()
    v = TestClient(appmod.app).post("/api/join", json={"code": live["lesson"]["code"], "label": "קבוצה ט"}).json()
    g = {x["term"]: x["def"] for x in v["glossary"]}
    assert "מהירות סינכרונית" not in g and g["מומנט"].startswith("כמה חזק")
