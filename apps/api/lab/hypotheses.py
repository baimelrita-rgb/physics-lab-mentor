"""Free-text hypotheses (docs/21, section 8; docs/23, stage 4).

The group writes its own explanations; each one is mapped to a hypothesis code of brain 1 by the phrases
written there (Hebrew prefixes and endings allowed, as in the reason check). The code is for the teacher
and the diagnosis only: the tablet never shows a list of hypotheses. Text that matches nothing stays
`unmapped`; with an AI key it may be classified later (teacher information only).
"""
from __future__ import annotations

from . import brains
from .reasoncheck import _phrase_at, _tokens


def map_code(text: str, codes: list[str]) -> str | None:
    """The code whose phrases best match the text; None when nothing matches or two codes tie."""
    toks = _tokens(text)
    hyps = brains.knowledge().get("hypotheses", {})
    scores: dict[str, int] = {}
    for code in codes:
        # every phrase that occurs adds its length in words: more and longer evidence for the code
        score = sum(max((_phrase_at(toks, i, phrase) for i in range(len(toks))), default=0)
                    for phrase in hyps.get(code, {}).get("phrases", []))
        if score:
            scores[code] = score
    if not scores:
        return None
    top = max(scores.values())
    winners = [c for c, s in scores.items() if s == top]
    return winners[0] if len(winners) == 1 else None


def normalize(items: list[dict], codes: list[str]) -> list[dict]:
    out = []
    for it in items:
        text = " ".join(str(it.get("text", "")).split())[:300]
        expect = " ".join(str(it.get("expect", "")).split())[:300]
        if not text:
            continue
        out.append({"text": text, "expect": expect, "code": map_code(text, codes),
                    "evidence": [str(e)[:60] for e in (it.get("evidence") or [])][:6]})
    return out
