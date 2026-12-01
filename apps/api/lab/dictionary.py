"""Questions a student asks that the mentor can answer from data, with no model (improvement plan A5, L3).

    definition  "מה זה החלקה?", "מה פירוש מומנט", or a glossary term with a question mark
                -> the simple definition from content/glossary.yaml
    confusion   "לא הבנו", "מה עושים", "תקועים"
                -> one sentence about what to do now in this step, and an offer of a hint

Checked in code, before any model, so it works the same with Claude, the simulated provider or none.
A reply never contains a leak term of the exercise (the answer wall); if it would, there is no reply
and the question goes on to the normal path.
"""
from __future__ import annotations

import re

from . import content

DEFINITION = re.compile(r"(מה\s+(זה|זאת|זו|הם|הן|פירוש|הכוונה|משמעות)|מהו|מהי|מהם|מה\s+נקרא|הסבר\s+(על|ל)|תסביר\s+(לי\s+)?(מה\s+)?(זה\s+)?|what\s+is|ما\s+معنى|شو\s+يعني)", re.I)
CONFUSION = re.compile(r"(לא\s+הבנ|לא\s+מבינ|לא\s+ברור|מה\s+(עושים|לעשות|צריך\s+לעשות)|איך\s+(ממשיכים|עושים|מתחילים|מתקדמים)|תקוע|אין\s+לנו\s+מושג|אבודים|לא\s+יודעים\s+מה)")

# What to do now, per step (data-like, one sentence each; every one ends the way the mentor does: a question).
NEXT = {
    "HYPOTHESIZE": "בחרו את ההשערה שנראית לכם הכי סבירה: אפשר לשנות אותה אחר כך. רוצים רמז?",
    "EVIDENCE": "פתחו ערוץ שיכול לבדוק את ההשערה שלכם, ושמרו ממנו קריאה אחת לפני השינוי ואחת אחריו. רוצים רמז?",
    "REASON": "סמנו את הקריאות שמראות מה השתנה, וכתבו במשפט אחד מה ראיתם בהן. רוצים רמז?",
    "RECHECK": "שמרו קריאה אחת מההמשך של ההקלטה, ובדקו אם המסקנה שלכם עדיין מחזיקה. רוצים רמז?",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("־", " ").replace("״", '"').strip())


def _words(term: str) -> list[str]:
    return [w for w in re.split(r"[\s/]+", _norm(term)) if len(w) >= 4]


def find_term(text: str) -> dict | None:
    """The glossary entry the text asks about: the whole term, one of its words or a listed alias."""
    t = _norm(text)
    tokens = t.replace("?", " ").replace(",", " ").split()
    # a word with up to two prefix letters (ה, ב, ל, ו, מ, ש...) still counts: "ההחלקה" is "החלקה"
    has = lambda w: any(k == w or k[1:] == w or k[2:] == w for k in tokens)
    best, score = None, 0
    for g in content.glossary_full():
        for n in [_norm(g["term"])] + [_norm(a) for a in g.get("aka", [])]:
            if n and (n in t if " " in n else has(n)) and len(n) > score:
                best, score = g, len(n)
        for w in _words(g["term"]):
            if has(w) and len(w) > score:
                best, score = g, len(w)
    return best


def _leaks(text: str, leak_terms: list[str]) -> bool:
    low = _norm(text)
    return any(t and _norm(t) in low for t in leak_terms)


def intent_of(text: str) -> str | None:
    t = _norm(text)
    if CONFUSION.search(t) and not find_term(t):
        return "confusion"
    term = find_term(t)
    if term and (DEFINITION.search(t) or len(t.replace("?", "").split()) <= 3):    # not any question that names a term
        return "definition"
    if CONFUSION.search(t):
        return "confusion"
    return None


def reply(text: str, state: str, leak_terms: list[str]) -> dict | None:
    """{intent, text, chips, term} or None when this question is not a definition or a confusion."""
    intent = intent_of(text)
    if intent == "definition":
        g = find_term(text)
        out = f"{g['term']}: {g['def']} איך זה קשור למה שאתם בודקים?"
        return None if _leaks(out, leak_terms) else {"intent": "definition", "text": out, "term": g["term"], "chips": ["חזרה לגרף"]}
    if intent == "confusion":
        out = NEXT.get(state)
        if out and not _leaks(out, leak_terms):
            return {"intent": "confusion", "text": out, "term": None, "chips": ["כן, רמז"]}
    return None
