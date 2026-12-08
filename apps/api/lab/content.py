"""Load content files. Student-facing content and the answer key are kept apart."""
from __future__ import annotations

import contextlib
import contextvars
import copy
import json
import os
import re
import threading
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CONTENT = ROOT / "content"
DATA = ROOT / "data"


def _load(name: str) -> dict:
    return yaml.safe_load((CONTENT / name).read_text(encoding="utf-8"))


@lru_cache
def channels() -> dict:
    return _load("channels.yaml")


@lru_cache
def glossary_full() -> list[dict]:
    """Terms with their aliases (`aka`): for the mentor's own matching. Never sent to a student: an alias can be
    a word the exercise must not say."""
    f = CONTENT / "glossary.yaml"
    return _load("glossary.yaml")["terms"] if f.exists() else []


def glossary() -> list[dict]:
    """What a student's screen gets: the term and its definition."""
    return [{"term": g["term"], "def": g["def"]} for g in glossary_full()]


@lru_cache
def channel_index() -> dict[str, dict]:
    out = {}
    for g in channels()["groups"]:
        for c in g["channels"]:
            out[c["key"]] = {**c, "group": g["id"], "group_title": g["title"]}
    return out


# Approvals made by the coordinator (the safety limits) are a layer over the repository files.
# Each tenant (school / network) has its own layer, so one school's edits never reach another
# (MVP package 4). The request's tenant is set once by the server (app.guard) in a context variable.
DEFAULT_TENANT = "default"
_TENANT: contextvars.ContextVar[str] = contextvars.ContextVar("tenant", default=DEFAULT_TENANT)
_TENANT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def valid_tenant(t: str) -> bool:
    return bool(_TENANT_ID.match(t or ""))


def current_tenant() -> str:
    return _TENANT.get()


def set_tenant(t: str):
    if not valid_tenant(t):
        raise ValueError("bad tenant id")
    return _TENANT.set(t)


@contextlib.contextmanager
def use_tenant(t: str):
    token = set_tenant(t)
    try:
        yield
    finally:
        _TENANT.reset(token)


def overrides_file(tenant: str | None = None) -> Path:
    tenant = tenant or current_tenant()
    name = "content_overrides.json" if tenant == DEFAULT_TENANT else f"content_overrides.{tenant}.json"
    return Path(os.environ.get("STATE_DIR", ROOT / "var" / "state")) / name


def overrides() -> dict:
    f = overrides_file()
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save_overrides(data: dict):
    """Writes the tenant's layer (atomically) and reloads the content."""
    f = overrides_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    reload()


def set_path(d: dict, path: str, value):
    *parents, last = path.split(".")
    for p in parents:
        d = d.setdefault(p, {})
    d[last] = value


def get_path(d: dict, path: str):
    for p in path.split("."):
        d = d[p]
    return d


def _apply(base: dict, layer: dict) -> dict:
    out = copy.deepcopy(base)
    for eid, fields in layer.items():
        if eid in out:
            for path, value in fields.items():
                set_path(out[eid], path, value)
    return out


@lru_cache
def base_exercises() -> dict:
    return _load("exercises.yaml")


@lru_cache
def base_answer_key() -> dict:
    return _load("answer_key.yaml")


_CACHE: dict[tuple[str, str], dict] = {}
_CACHE_LOCK = threading.Lock()


def _cached(kind: str, build) -> dict:
    k = (kind, current_tenant())
    with _CACHE_LOCK:
        if k not in _CACHE:
            _CACHE[k] = build()
        return _CACHE[k]


def library() -> dict:
    """Exercises the generator wrote and a teacher added, for the current tenant:
    {exercise id: {"exercise": ..., "key": ..., "from": proposal info}}."""
    return overrides().get("library", {})


def base_exercise(eid: str) -> dict:
    """The exercise before any edit: the repository file, or the generated original."""
    ex = base_exercises()["exercises"].get(eid)
    return ex if ex is not None else library()[eid]["exercise"]


def base_key(eid: str) -> dict:
    k = base_answer_key().get(eid)
    return k if k is not None else library()[eid]["key"]


def exercises() -> dict:
    """Exercises of the current tenant (repository files + generated library + that tenant's edits)."""
    def build():
        from . import brains
        data = copy.deepcopy(base_exercises())
        for eid, item in library().items():
            data["exercises"].setdefault(eid, copy.deepcopy(item["exercise"]))
        data["exercises"] = _apply(data["exercises"], overrides().get("exercises", {}))
        k = brains.knowledge()                      # brain 1 is the single source of both
        data["hypotheses"] = {h: v["label"] for h, v in k["hypotheses"].items()}
        data["knowledge_cards"] = copy.deepcopy(k["cards"])
        return data
    return _cached("exercises", build)


def answer_key() -> dict:
    """Server only. Only diagnosis.py and the teacher API may call this."""
    def build():
        from . import brains
        base = copy.deepcopy(base_answer_key())
        for eid, item in library().items():
            base.setdefault(eid, copy.deepcopy(item["key"]))
        key = _apply(base, overrides().get("answer_key", {}))
        key["misconception_redirects"] = {m: v["redirect"] for m, v in brains.knowledge()["misconceptions"].items()}
        return key
    return _cached("key", build)


def snapshot(exercise_id: str) -> dict:
    """Frozen copy of everything a session needs about its exercise, with a short version id.
    A session keeps this copy, so editing the exercise later never changes a running or
    graded session (MVP package 5)."""
    import hashlib
    doc = {"exercise": copy.deepcopy(exercises()["exercises"][exercise_id]),
           "key": copy.deepcopy(answer_key()[exercise_id]),
           "redirects": copy.deepcopy(answer_key().get("misconception_redirects", {}))}
    raw = json.dumps(doc, ensure_ascii=False, sort_keys=True).encode()
    doc["version"] = hashlib.sha256(raw).hexdigest()[:12]
    doc["tenant"] = current_tenant()
    return doc


def reload():
    with _CACHE_LOCK:
        _CACHE.clear()


def exercise_number(exercise_id: str) -> str:
    """How an exercise is named in lists: "תרגיל 3" for the numbered recording exercises; for any other
    exercise (an inquiry exercise, a generated one) the first part of its title."""
    tail = exercise_id.split("-")[-1]
    if tail.isdigit() and exercise_id in exercises()["exercises"]:      # not EXP-1: an inquiry exercise
        return f"תרגיל {int(tail)}"
    try:
        from .flow import exercise
        return exercise(exercise_id)["title"].split("·")[0].strip()
    except KeyError:
        return exercise_id
