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


_CACHE: dict[tuple[str, str], dict] = {}
_CACHE_LOCK = threading.Lock()


def reload():
    with _CACHE_LOCK:
        _CACHE.clear()


def exercise_number(exercise_id: str) -> str:
    """How an exercise is named in lists: the first part of its title ("תרגיל 1", "ניסוי ראשון")."""
    from .flow import exercises
    exs = exercises()
    ex = exs.get(exercise_id) or next((x for x in exs.values() if x.get("replaces") == exercise_id), None)   # an old id
    return ex["title"].split("·")[0].strip() if ex else exercise_id
