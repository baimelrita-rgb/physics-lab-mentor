"""Does the reason say it in words? (improvement plan round 2, step 3.1)

diagnosis.evaluate() decides from the cited readings whether the evidence is there. This module
decides whether the group explained it, by fixed rules from content/brains/reasoning.yaml:

    list             no word says what happened (a list of keywords)
    filler           too few words of their own after the sentence starters, or one word repeated
    channels         a kind of evidence the key needs is not named in the text
    direction        channels are named, but none with what happened in it
    wrong_direction  "the frequency dropped" when the recording shows it stayed
    number           a number that is not in any saved reading

Deterministic and instant. No model is involved, and the result never reveals the answer.
"""
from __future__ import annotations

import re
from functools import lru_cache

import yaml

from . import brains, content

PREFIX = "והשבלכמ"
TOKEN = re.compile(r"°[A-Za-z]+|%|[א-ת״\"']+|[A-Za-z·]+|\d+(?:[.,]\d+)*|[,.;:!?]")   # °C and % are units
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
PUNCT = {",", ".", ";", ":", "!", "?"}


def to_number(raw: str) -> float | None:
    """Round 3: "1,467" is one thousand four hundred (a thousands separator), "2,2" and "0.65" are decimals."""
    if re.fullmatch(r"\d{1,3}(,\d{3})+", raw):
        raw = raw.replace(",", "")
    raw = raw.replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


@lru_cache
def rules() -> dict:
    return yaml.safe_load((content.CONTENT / "brains" / "reasoning.yaml").read_text(encoding="utf-8"))


def _tokens(text: str) -> list[str]:
    return TOKEN.findall(text or "")


def _hebrew(w: str) -> bool:
    return bool(re.match(r"[א-ת]", w))


def _match(token: str, word: str) -> bool:
    """A Hebrew word matches with up to three prefix letters and any ending ("והמומנט", "מומנטים");
    a Latin word or letter only as itself."""
    if _hebrew(word):
        t = token
        for _ in range(4):
            if t.startswith(word):
                return True
            if t and t[0] in PREFIX:
                t = t[1:]
            else:
                break
        return False
    return token.lower() == word.lower()


def _phrase_at(tokens: list[str], i: int, phrase: str) -> int:
    """Length of `phrase` (in tokens) if it starts at tokens[i], else 0."""
    parts = phrase.split()
    if i + len(parts) > len(tokens):
        return 0
    if not _match(tokens[i], parts[0]):
        return 0
    if all(tokens[i + k] == parts[k] or _match(tokens[i + k], parts[k]) for k in range(1, len(parts))):
        return len(parts)
    return 0


def directions_in(tokens: list[str]) -> list[tuple[int, str]]:
    """[(token index, up|down|same|quality)]. "לא" before up/down reads as same."""
    out = []
    dirs = rules()["directions"]
    i = 0
    while i < len(tokens):
        hit = None
        for kind in ("same", "quality", "up", "down"):           # multi-word "same" phrases first ("לא השתנה")
            for ph in sorted(dirs[kind], key=lambda p: -len(p.split())):
                n = _phrase_at(tokens, i, ph)
                if n:
                    hit = (kind, n)
                    break
            if hit:
                break
        if hit:
            kind, n = hit
            if kind in ("up", "down") and i > 0 and tokens[i - 1] in ("לא", "ולא"):
                kind = "same"
            out.append((i, kind))
            i += n
        else:
            i += 1
    return out


def channels_in(tokens: list[str], keys: list[str]) -> dict[str, list[int]]:
    """{channel key: [token indexes where it is named]} for the given channels."""
    words = rules()["channel_words"]
    out: dict[str, list[int]] = {}
    for k in keys:
        for i, t in enumerate(tokens):
            if any(_match(t, w) for w in words.get(k, [])):
                out.setdefault(k, []).append(i)
    return out


def _strip_starters(text: str) -> str:
    for st in sorted(rules()["starters"], key=len, reverse=True):
        text = text.replace(st, " ")
    return text


def check(text: str, *, key: dict, hypothesis: str | None, readings: list[dict], ex: dict,
          actual: dict[str, str | None], simple: bool = False, seen: list[float] | None = None) -> list[dict]:
    """Problems with the reason's words, most important first: [{code, message, ...}]. Empty = fine.
    `actual` maps a channel key to what the recording really did on it (up/down/same/None)."""
    r = rules()
    msg = r["messages"]
    own = _tokens(_strip_starters(text))
    words = [t for t in own if not NUMBER.fullmatch(t) and t not in PUNCT]
    every_channel = [w for ws in r["channel_words"].values() for w in ws]
    repeatable = [w for w in words if not any(_match(w, c) for c in every_channel)]
    problems: list[dict] = []

    # filler: too few words of their own, or one word again and again
    minimum = r["min_own_words_simple"] if simple else r["min_own_words"]
    counts: dict[str, int] = {}
    for w in repeatable:                                  # round 3: "התדר ... התדר ... התדר" is not filling
        counts[w] = counts.get(w, 0) + 1
    if len(set(words)) < minimum or max(counts.values(), default=0) > r["max_repeats"]:
        problems.append({"code": "filler", "message": msg["filler"]})

    tokens = _tokens(text)
    dirs = directions_in(tokens)
    insufficient = brains.is_open_answer(hypothesis)
    if not dirs and not insufficient:
        problems.append({"code": "list", "message": msg["list"]})

    if not insufficient:
        # every kind of evidence in the key is named (at most two are required)
        groups: list[set[str]] = []
        for item in key.get("evidence", []):
            g = set(item["any_of"])
            if g not in groups:
                groups.append(g)
        named = channels_in(tokens, sorted({c for g in groups for c in g}))
        missing = [g for g in groups if not (g & set(named))]
        if len(groups) - len(missing) < min(2, len(groups)):
            problems.append({"code": "channels", "message": msg["channels"]})

        # a direction next to a named channel, and it matches the recording
        names = content.channel_index()
        anywhere = channels_in(tokens, list(r["channel_words"]))      # every channel the sentence names
        breaks = set(r.get("clause_breaks", []))
        attached = []
        for ch, places in named.items():
            for p in places:
                # Round 3: the direction belongs to this channel only inside its own clause: it stops at a
                # comma, at "ולכן / כי / ולא ...", and at the next channel named (any channel, not only evidence).
                stop = len(tokens)
                for q in range(p + 1, len(tokens)):
                    if tokens[q] in PUNCT or tokens[q] in breaks or any(q in ps for c2, ps in anywhere.items() if c2 != ch):
                        stop = q
                        break
                nxt = [(i, d) for i, d in dirs if p < i < min(stop, p + 6)]
                if nxt:
                    attached.append((ch, nxt[0][1]))
        if named and dirs and not attached:
            problems.append({"code": "direction", "message": msg["direction"]})
        for ch, d in attached:
            real = actual.get(ch)
            if d in ("up", "down", "same") and real in ("up", "down", "same") and d != real:
                problems.append({"code": "wrong_direction", "channel": ch,
                                 "message": msg["wrong_direction"].format(channel=names[ch]["name"])})
                break

    # numbers come from the readings (or are small counts)
    tol = r["number_tolerance"]
    # Round 3: a number the group saw on its graphs counts too, not only the readings it saved.
    known = [rd["value"] for rd in readings if rd.get("value") is not None] + [rd["t"] for rd in readings] + list(seen or [])
    for raw in NUMBER.findall(text or ""):
        n = to_number(raw)
        if n is None:
            continue
        if (n.is_integer() and n <= r["free_numbers_up_to"]) or any(abs(n - v) <= tol * max(abs(v), 1e-9) for v in known):
            continue
        problems.append({"code": "number", "number": raw, "message": msg["number"].format(number=raw)})
        break
    return problems


WORD_OF = {"up": "עלה", "down": "ירד", "same": "נשאר", "missing": "חסר", "stale": "ישן ולא התעדכן"}


def model_reason(key: dict, actual: dict[str, str | None]) -> str:
    """A sentence a careful group would write, from the key and the recording. Used by the exercise
    generator's simulated group, and by tests, to show a correct reason passes the rules."""
    names = content.channel_index()
    parts, seen = [], set()
    for item in key.get("evidence", []):
        ch = item["any_of"][0]
        state = item.get("quality") or actual.get(ch) or "same"
        if (ch, state) in seen:
            continue
        seen.add((ch, state))
        parts.append(f"{names[ch]['name']} {WORD_OF.get(state, 'נשאר')}")
    return "ראינו בגרף ש" + " ו".join(parts) + ", ולכן זו ההשערה שלנו"
