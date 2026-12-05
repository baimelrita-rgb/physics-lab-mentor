"""docs/23, stage 1: the structure knows no experiment.

No channel key, role, control, station id, hypothesis or misconception code, and no word of one station's
domain, may appear in the code of the structure (apps/api/lab, apps/web/src). Comments and docstrings may
explain with examples; strings and code may not. The few exceptions below are listed with their reason
and must shrink, never grow (docs/23: the old runtime leaves in stage 10).
"""
import io
import re
import tokenize
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CONTENT = ROOT / "content"

# file -> reason. Only these may still name content.
ALLOW = {
    "apps/api/lab/demo.py": "invented demo data (a demo class), not structure",
    "apps/api/lab/ai_provider.py": "the simulated provider imitates a model; its heuristics stand in for the model",
}
# "מנוע" alone is also "engine" (מנוע ההרצה, מנוע האבחון), so the motor is caught by its other words.
DOMAIN_WORDS = ["ווסת", "וסת", "בלם", "תלת־פאזי", "סל״ד", "מנוע השראה", "המנוע",
                "גוף חימום", "גוף החימום", "מאוורר", "לוח האלומיניום"]      # the second station (genericity test 3)


def _content_names() -> set[str]:
    names = set()
    for g in yaml.safe_load((CONTENT / "channels.yaml").read_text(encoding="utf-8"))["groups"]:
        names |= {c["key"] for c in g["channels"]}
    for p in (CONTENT / "brains" / "stations").glob("*.yaml"):
        st = yaml.safe_load(p.read_text(encoding="utf-8"))
        names |= {st["id"]} | set(st.get("roles", {})) | set(st.get("controls", {})) | set(st.get("instruments", {}))
        names |= {c["key"] for c in st.get("extra_channels", [])} | {i["id"] for i in st.get("instances", [])}
    for p in (CONTENT / "brains" / "formats").glob("*.yaml"):
        names |= set(yaml.safe_load(p.read_text(encoding="utf-8"))["fields"])
    kn = yaml.safe_load((CONTENT / "brains" / "knowledge.yaml").read_text(encoding="utf-8"))
    names |= set(kn["hypotheses"]) | set(kn["misconceptions"])
    # generic bookkeeping words that also happen to be column names
    names -= {"run_id", "station_id", "timestamp_utc", "sample_index", "data_origin", "student_hypothesis"}
    # A bare lowercase word (a control called "load") is also ordinary code; keys and roles have "_" or "-".
    return {n for n in names if not re.fullmatch(r"[a-z]+", n)}


def _python_code(text: str) -> str:
    """Python source without comments and docstrings."""
    out, prev = [], tokenize.NEWLINE
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            continue
        if tok.type == tokenize.STRING and prev in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.NL):
            prev = tok.type
            continue                                   # a docstring
        if tok.type not in (tokenize.NL, tokenize.COMMENT):
            prev = tok.type
        out.append(tok.string)
    return " ".join(out)


def _ts_code(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"\{/\*.*?\*/\}", " ", text, flags=re.S)
    return re.sub(r"(^|[^:])//[^\n]*", r"\1", text)


def _violations() -> dict[str, list[str]]:
    names = _content_names()
    found = {}
    files = list((ROOT / "apps/api/lab").rglob("*.py")) + list((ROOT / "apps/web/src").rglob("*.ts*"))
    for f in files:
        rel = str(f.relative_to(ROOT))
        if rel in ALLOW:
            continue
        raw = f.read_text(encoding="utf-8")
        code = _python_code(raw) if f.suffix == ".py" else _ts_code(raw)
        hits = sorted({n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", code)})
        hits += [w for w in DOMAIN_WORDS if w in code]
        if hits:
            found[rel] = hits
    return found


def test_the_structure_names_no_content():
    assert _violations() == {}


def test_the_exceptions_are_real():
    """Every allowed file still exists; drop an exception the day it is no longer needed."""
    for rel in ALLOW:
        assert (ROOT / rel).exists(), rel
