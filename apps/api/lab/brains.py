"""The three brains as data (architecture doc: "שלושת המוחות כנתונים").

    brain 1 · knowledge   content/brains/knowledge.yaml      concepts, cards, hypotheses, misconceptions
                          content/brains/syllabus.yaml       levels, syllabus topics, style per level (docs/19)
    brain 2 · stations    content/brains/stations/*.yaml     station types: path, channel roles
    brain 3 · labels      content/brains/labels.yaml         what really happened in each recording

`problems()` checks the brains against each other and against the recordings; the server refuses
to start on a broken brain (app startup), and the tests run the same checks.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from . import content

BRAINS = content.CONTENT / "brains"
DIRECTIONS = ("up", "down")
REL = 0.02          # a change smaller than 2 % of the level does not count as a change


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache
def knowledge() -> dict:
    return _load(BRAINS / "knowledge.yaml")


@lru_cache
def stations() -> dict[str, dict]:
    return {d["id"]: d for d in (_load(p) for p in sorted((BRAINS / "stations").glob("*.yaml")))}


@lru_cache
def labels() -> dict[str, dict]:
    return _load(BRAINS / "labels.yaml").get("labels", {})


@lru_cache
def moves() -> dict:
    """Why the mentor said what it said (content/brains/moves.yaml)."""
    return _load(BRAINS / "moves.yaml")


INTENT_MOVE = {"definition": "definition", "confusion": "confusion", "distress": "distress", "hazard": "hazard",
               "struggling": "struggling", "offensive": "offensive", "language": "confusion",
               "off_topic": "off_topic", "answer_request": "answer_request", "unclear": "unclear"}


def explain(move: str, source: str = "static", provider: str = "", state: str = "") -> dict:
    """{move, why, label, source, source_label} for a mentor reply. Unknown moves read as a probe."""
    data = moves()
    m = move if move in data["moves"] else ("hint" if move.startswith("hint") else "probe")
    tag = "simulated" if source == "llm" and provider == "simulated" else source
    why = (data.get("by_state", {}).get(m) or {}).get(state) or data["moves"][m]["why"]
    return {"move": m, "why": why, "label": data["moves"][m]["teacher"],
            "source": source, "source_label": data["sources"].get(tag, data["sources"]["static"])}


def reload():
    for f in (knowledge, stations, labels, moves, syllabus):
        f.cache_clear()


# ---------------------------------------------------------------- brain 1 · syllabus and levels (docs/19)

@lru_cache
def syllabus() -> dict:
    return _load(BRAINS / "syllabus.yaml")


def levels() -> list[dict]:
    return syllabus().get("levels", [])


def level_ids() -> list[str]:
    return [l["id"] for l in levels()]


def level(level_id: str | None) -> dict:
    """The level record; an unknown or empty id is the default level."""
    ids = level_ids()
    lid = level_id if level_id in ids else syllabus().get("default_level", ids[0] if ids else None)
    return next((l for l in levels() if l["id"] == lid), {"id": lid, "style": {}})


def level_tag(level_id: str | None) -> dict:
    """For reports and screens (docs/20, B1): the lesson's level id and label; a lesson saved without a level
    says so instead of showing the default level as if the teacher had chosen it."""
    if level_id and level_id in level_ids():
        return {"level": level_id, "level_label": level(level_id).get("label", level_id)}
    return {"level": "", "level_label": "לא נקבעה"}


def level_of(grade: str, units: int | None = None) -> str:
    """'י״א', 5 -> 'G11-5'. Without a match on units, the first level of that grade."""
    same = [l for l in levels() if l["grade"] == grade]
    hit = next((l for l in same if l.get("units") == units), same[0] if same else None)
    return hit["id"] if hit else syllabus().get("default_level")


def _rank(level_id: str | None) -> int:
    ids = level_ids()
    return ids.index(level_id) if level_id in ids else ids.index(level(None)["id"])


def concept_level(concept_id: str) -> str | None:
    """The level from which a concept is taught (its syllabus topic)."""
    for t in syllabus().get("topics", {}).values():
        if concept_id in (t.get("concepts") or {}):
            return t["concepts"][concept_id]
    return None


def topic_of(concept_id: str) -> dict | None:
    return next(({"id": k, **v} for k, v in syllabus().get("topics", {}).items() if concept_id in (v.get("concepts") or {})), None)


def _card_concept(card_id: str) -> str | None:
    return next((c for c, v in knowledge().get("concepts", {}).items() if v.get("card") == card_id), None)


def pick_version(versions: dict | None, level_id: str | None) -> str | None:
    """Which level version of a text a level reads (docs/20, A1): the version of that level or the nearest
    lower one. The text's own fields are written for the default level, so a version of a younger level is
    used only below the default level, and an older one from its level up. One rule for cards, comprehension
    questions and the glossary."""
    versions = versions or {}
    r, base = _rank(level_id), _rank(level(None)["id"])
    best = max((lid for lid in versions if lid in level_ids() and _rank(lid) <= r), key=_rank, default=None)
    if best and base <= r and _rank(best) < base:
        return None
    return best


def term_taught(entry: dict, level_id: str | None) -> bool:
    """A glossary term is taught from its `from` level (the youngest level when it names none)."""
    return _rank(entry.get("from") or level_ids()[0]) <= _rank(level(level_id)["id"])


def glossary_for(level_id: str | None) -> list[dict]:
    """The glossary in the words of a level (docs/20, A2): {term, def, taught}. Aliases, translations and
    the other versions stay on the server."""
    from . import content
    out = []
    for g in content.glossary_full():
        v = pick_version(g.get("by_level"), level_id)
        out.append({"term": g["term"], "def": (g["by_level"][v].get("def") if v else None) or g["def"],
                    "taught": term_taught(g, level_id)})
    return out


def card_for(card_id: str, card: dict, level_id: str | None, simple: bool = False) -> dict:
    """The student-facing card for a level: the version written for that level (or the nearest lower
    one), then the simple wording if the display is simple. Facts and versions never reach the tablet."""
    r = _rank(level_id)
    out = {k: card[k] for k in ("title", "body", "formula", "formula_note", "aspects") if k in card}
    versions = card.get("by_level") or {}
    base = _rank(level(None)["id"])
    best = pick_version(versions, level_id)
    if best:
        out.update({k: v for k, v in versions[best].items() if k in ("title", "body", "formula", "formula_note")})
    if simple and card.get("simple") and not (best and "body" in versions[best] and _rank(best) < base):
        out["body"] = card["simple"]          # a version for a young level is already plain
    lv = level(level_id)
    out["formula_mode"] = "tip" if (simple or lv.get("formulas") == "tip") else "card"
    return out


def levels_for_cards(card_ids: list[str]) -> list[str]:
    """The levels at which every card of an exercise is in the syllabus (its concept is taught)."""
    kn = knowledge().get("concepts", {})
    need = [c for c, v in kn.items() if v.get("card") in card_ids]
    return [l for l in level_ids() if all(_rank(concept_level(c) or l) <= _rank(l) for c in need)]


def check_for(check: dict, level_id: str | None) -> dict:
    """An exercise's comprehension question in the words of a level (docs/19). Only question, choices and
    explain may change; the order of the choices stays, so the answer key holds for every level."""
    versions = check.get("by_level") or {}
    best = pick_version(versions, level_id)
    out = {k: v for k, v in check.items() if k != "by_level"}
    if best:
        out.update({k: v for k, v in versions[best].items() if k in ("question", "choices", "explain")})
    return out


def facts_for(card_ids: list[str], level_id: str | None) -> list[str]:
    """Allowed facts of these cards at this level, for the mentor (and Claude's prompt)."""
    r, cards, out = _rank(level_id), knowledge().get("cards", {}), []
    for cid in card_ids:
        for f in (cards.get(cid) or {}).get("facts", []):
            if _rank(f.get("from")) <= r:
                out.append(f["text"])
    return out


def for_level(level_id: str | None, card_ids: list[str] | None = None) -> dict:
    """One package of brain 1 for a lesson level: which concepts are in the syllabus at this level, the
    cards as the group sees them, the facts the mentor may use and the style to say them in.
    This is the single retrieval point: the tablet, the fixed texts and the Claude prompts all use it."""
    lv = level(level_id)
    r = _rank(lv["id"])
    kn = knowledge()
    concepts = [c for c in kn.get("concepts", {}) if _rank(concept_level(c) or lv["id"]) <= r]
    ids = card_ids if card_ids is not None else [kn["concepts"][c]["card"] for c in concepts if kn["concepts"][c].get("card")]
    return {
        "level": {k: lv.get(k) for k in ("id", "grade", "units", "label", "simple_default", "formulas", "numbers")},
        "style": lv.get("style", {}),
        "concepts": [{"id": c, "title": kn["concepts"][c]["title"], "topic": (topic_of(c) or {}).get("title")} for c in concepts],
        "cards": {cid: card_for(cid, kn["cards"][cid], lv["id"]) for cid in ids if cid in kn.get("cards", {})},
        "facts": facts_for(ids, lv["id"]),
    }


def default_station_type() -> str:
    """The station type of an exercise that names none: the one marked `default: true` in brain 2,
    or the only one. No station type is named in code (docs/23, stage 1)."""
    st = stations()
    marked = [k for k, v in st.items() if v.get("default")]
    return marked[0] if marked else next(iter(st))


def station_type_of(ex: dict | None) -> str:
    return (ex or {}).get("station_type") or default_station_type()


def station(type_id: str | None = None) -> dict:
    return stations()[type_id or default_station_type()]


def describe_station(type_id: str | None = None) -> str:
    """How the AI gateway names the station in its instructions."""
    s = station(type_id)
    return s.get("describe") or s["title"]


# ---------------------------------------------------------------- brain 1 · kinds instead of codes
def hypothesis_kind(code: str | None) -> str | None:
    """change | fault | none. Code asks for the kind, never for a hypothesis code (docs/23, stage 1)."""
    return (knowledge().get("hypotheses", {}).get(code) or {}).get("kind") if code else None


def is_open_answer(code: str | None) -> bool:
    """The "the data do not decide" hypothesis (kind: none)."""
    return hypothesis_kind(code) == "none"


def is_fault_story(code: str | None) -> bool:
    """A hypothesis whose point is the measurement itself (kind: fault), or the open answer."""
    return hypothesis_kind(code) in ("fault", "none")


def open_answer_code() -> str | None:
    return next((h for h, v in knowledge().get("hypotheses", {}).items() if v.get("kind") == "none"), None)


def quality_misconception(quality: str) -> str | None:
    """The misconception shown by a conclusion drawn from a reading of this quality (missing / stale)."""
    return next((m for m, v in knowledge().get("misconceptions", {}).items() if v.get("quality_fault") == quality), None)


def quality_misconceptions() -> set[str]:
    return {m for m, v in knowledge().get("misconceptions", {}).items() if v.get("quality_fault")}


def role_channels(type_id: str, role: str) -> list[str]:
    return list(station(type_id)["roles"].get(role, []))


def role_of(type_id: str, channel: str) -> str | None:
    return next((r for r, chs in station(type_id)["roles"].items() if channel in chs), None)


def station_view(type_id: str | None = None) -> dict:
    """What the screens need to draw a station: title and energy path."""
    s = station(type_id)
    return {"id": s["id"], "title": s["title"], "short": s.get("short", ""), "path": s["path"]}


# ---------------------------------------------------------------- data checks
def _series(rec, channel: str, a: int, b: int) -> list:
    return [rec.samples[t] for t in range(max(0, a), min(b, rec.duration) + 1)]


def _mean(rec, channel: str, a: int, b: int) -> float | None:
    vals = [s.values.get(channel) for s in _series(rec, channel, a, b)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _quality(rec, channel: str, t: int) -> str:
    meta = content.channel_index().get(channel, {})
    s = rec.samples[t]
    if s.values.get(channel) is None:
        return "missing"
    if meta.get("quality") and s.flags.get(meta["quality"]) not in (None, "ok"):
        return s.flags[meta["quality"]]
    return "ok"


def label_windows(label: dict, duration: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """(before, after) windows of a label: before the change, and once it has settled."""
    a, b = label["change"]
    end = label.get("hold", [b, b])[1] if label.get("hold") else duration
    return (0, max(0, a - 1)), (min(b + 1, duration), min(end, duration))


def check_label(rid: str, label: dict, recordings: dict) -> list[str]:
    """Does the label say what the data show? Returns problems (empty = consistent)."""
    from .ingest import resolve
    out = []
    rec = resolve(recordings, rid)
    if rec is None:
        return [f"{rid}: no such recording in data/"]
    st = label.get("station_type")
    if st not in stations():
        return [f"{rid}: unknown station type {st}"]
    known = {c for chs in station(st)["roles"].values() for c in chs}
    before, after = label_windows(label, rec.duration - 1)
    for ch, d in (label.get("effects") or {}).items():
        if ch not in known:
            out.append(f"{rid}: effect channel {ch} is not on station {st}")
            continue
        if d not in DIRECTIONS:
            out.append(f"{rid}: {ch} direction must be up or down")
            continue
        a, b = _mean(rec, ch, *before), _mean(rec, ch, *after)
        if a is None or b is None:
            out.append(f"{rid}: {ch} has no data before or after the change")
            continue
        moved = (b - a) / max(abs(a), 1e-9)
        if (d == "up" and moved <= REL) or (d == "down" and moved >= -REL):
            out.append(f"{rid}: label says {ch} goes {d}, data: {a:.3g} -> {b:.3g}")
    for ch in label.get("steady") or []:
        if ch not in known:
            out.append(f"{rid}: steady channel {ch} is not on station {st}")
            continue
        a, b = _mean(rec, ch, *before), _mean(rec, ch, *after)
        if a is not None and b is not None and abs(b - a) / max(abs(a), 1e-9) > REL:
            out.append(f"{rid}: label says {ch} stays, data: {a:.3g} -> {b:.3g}")
    for f in label.get("faults") or []:
        lo, hi = f["window"]
        bad = [t for t in range(lo, min(hi, rec.duration - 1) + 1) if _quality(rec, f["channel"], t) == f["kind"]]
        if len(bad) < (min(hi, rec.duration - 1) - lo + 1) * 0.8:
            out.append(f"{rid}: label says {f['channel']} is {f['kind']} in {lo}-{hi}, data agree in {len(bad)} seconds")
    return out


def solvability(recordings: dict | None = None) -> list[str]:
    """A simulated group must finish every inquiry exercise; with a control as the cause, a group that tests
    the wrong explanation must not get a match (the test discriminates). Recording exercises need their file."""
    from .flow import exercises as flow_exercises
    from .flow.student_sim import solve
    out = []
    for xid, ex in flow_exercises().items():
        if ex["source"]["kind"] == "recording" and not recordings:
            continue
        r = solve(ex, recordings=recordings)
        if r["ended"] != "done":
            out.append(f"exercise {xid}: a simulated group does not finish ({r['phase']}: {'; '.join(r['reasons'][:2])})")
        k = ex.get("key") or {}
        if k.get("control") or k.get("reveal") or k.get("compare") or k.get("directions"):
            w = solve(ex, recordings=recordings, wrong=True)
            if w["verdict"] == "matches":
                out.append(f"exercise {xid}: testing the wrong explanation also matches (the test does not discriminate)")
    return out


def _mentions(text: str, entry: dict) -> bool:
    return any(w and w in text for w in [entry["term"], *(entry.get("aka") or [])])


def glossary_problems(terms: list[dict] | None = None) -> list[str]:
    """docs/20, A4: levels named in the glossary exist; no definition, in any level's words, uses a term that
    is not taught yet at that level; and no card, in a level's words, uses one (unless the card lists it in
    `explains`: the card is where the term is introduced)."""
    from . import content
    terms = content.glossary_full() if terms is None else terms
    ids, out = level_ids(), []
    for g in terms:
        for lid in [g.get("from"), *(g.get("by_level") or {})]:
            if lid and lid not in ids:
                out.append(f"glossary {g['term']}: unknown level {lid}")
    if out:
        return out
    for g in terms:
        for lid in ids:
            v = pick_version(g.get("by_level"), lid)
            text = (g["by_level"][v].get("def") if v else None) or g["def"]
            for other in terms:
                if other is not g and not term_taught(other, lid) and _mentions(text, other):
                    out.append(f"glossary {g['term']}: the definition at {lid} uses {other['term']}, taught from {other.get('from')}")
    kn = knowledge()
    for cid, c in kn.get("concepts", {}).items():
        card = kn.get("cards", {}).get(c.get("card"))
        if not card:
            continue
        explains = set(card.get("explains") or [])
        for lid in ids:
            if concept_level(cid) and _rank(concept_level(cid)) > _rank(lid):
                continue                                   # the card is not read at this level
            body = card_for(c["card"], card, lid)["body"]
            for other in terms:
                if other["term"] not in explains and not term_taught(other, lid) and _mentions(body, other):
                    out.append(f"card {c['card']}: at {lid} uses {other['term']}, taught from {other.get('from')}")
    return sorted(set(out))


def problems(recordings: dict | None = None) -> list[str]:
    """Cross-checks of the three brains. Empty list = all consistent."""
    k, out = knowledge(), []
    from .contracts import check_content          # docs/23, stage 1: schemas and cross references
    out += check_content()
    if not out:                                   # docs/23, stage 6: every inquiry exercise is solved by a simulated group
        out += solvability(recordings)
    cards, concepts, hyps, mis = k.get("cards", {}), k.get("concepts", {}), k.get("hypotheses", {}), k.get("misconceptions", {})
    for cid, c in concepts.items():
        if c.get("card") not in cards:
            out.append(f"concept {cid}: card {c.get('card')} missing")
        for r in c.get("requires", []):
            if r not in concepts:
                out.append(f"concept {cid}: requires unknown {r}")
        for q in c.get("checks", []):
            if not all(isinstance(x, str) for x in q["choices"]):
                out.append(f"concept {cid}: every choice must be text (quote values with commas)")
            if not 0 <= q["answer"] < len(q["choices"]):
                out.append(f"concept {cid}: check answer out of range")
    for hid, h in hyps.items():
        for c in h.get("concepts", []):
            if c not in concepts:
                out.append(f"hypothesis {hid}: unknown concept {c}")
        for other, m in (h.get("confusions") or {}).items():
            if other not in hyps or m not in mis:
                out.append(f"hypothesis {hid}: confusion {other}->{m} unknown")
    for sid, s in stations().items():
        groups = {g["id"] for g in content.channels()["groups"]}
        for node in s.get("path", []):
            for g in node.get("groups", []):
                if g not in groups:
                    out.append(f"station {sid}: path group {g} not in channels.yaml")
        idx = set(content.channel_index()) | {c["key"] for c in s.get("extra_channels", [])}
        for role, chs in s.get("roles", {}).items():
            for ch in chs:
                if ch not in idx:
                    out.append(f"station {sid}: role {role} channel {ch} not in channels.yaml or extra_channels")
    # docs/19: the syllabus layer
    ids = level_ids()
    if syllabus().get("default_level") not in ids:
        out.append("syllabus: default_level is not a level")
    placed: dict[str, int] = {}
    for tid, t in syllabus().get("topics", {}).items():
        for c, lid in (t.get("concepts") or {}).items():
            placed[c] = placed.get(c, 0) + 1
            if c not in concepts:
                out.append(f"topic {tid}: unknown concept {c}")
            if lid not in ids:
                out.append(f"topic {tid}: concept {c} from unknown level {lid}")
    for c in concepts:
        if placed.get(c, 0) != 1:
            out.append(f"concept {c}: must be in exactly one syllabus topic")
    out += glossary_problems()
    leaks = set(leak_terms())
    for cid, card in cards.items():
        for lid in (card.get("by_level") or {}):
            if lid not in ids:
                out.append(f"card {cid}: version for unknown level {lid}")
        for f in card.get("facts", []):
            if f.get("from") not in ids:
                out.append(f"card {cid}: fact from unknown level {f.get('from')}")
            if any(t in f.get("text", "") for t in leaks):
                out.append(f"card {cid}: a fact contains a leak term")
    for rid, lab in labels().items():
        if lab.get("cause") not in hyps:
            out.append(f"label {rid}: unknown cause {lab.get('cause')}")
        if recordings is not None:
            out += check_label(rid, lab, recordings)
    return out


def leak_terms() -> list[str]:
    """Every word that reveals an answer: the leak_terms of all explanations of brain 1 (one source)."""
    return sorted({t for h in knowledge()["hypotheses"].values() for t in h.get("leak_terms", [])})
