"""Archetypes and inquiry exercises from content (content/archetypes, content/exercises)."""
from __future__ import annotations

from functools import lru_cache

import yaml

from .. import contracts


@lru_cache
def archetypes() -> dict[str, dict]:
    return {i: d for i, (_, d) in contracts._load_dir("archetype").items()}


@lru_cache
def exercises() -> dict[str, dict]:
    return {i: d for i, (_, d) in contracts._load_dir("exercise").items()}


def archetype(aid: str) -> dict:
    return archetypes()[aid]


def exercise(xid: str) -> dict:
    return exercises()[xid]


def is_inquiry(xid: str) -> bool:
    return xid in exercises()


def replacements(approved_only: bool = True) -> dict[str, str]:
    """docs/23, stage 10: {old recording exercise: the skeleton exercise that takes its place}. A version
    takes the place only once its content is approved, so teachers never trade an approved exercise for a
    draft; until then both are listed."""
    return {x["replaces"]: k for k, x in exercises().items()
            if x.get("replaces") and (not approved_only or x.get("status") == "approved")}


def reload():
    archetypes.cache_clear()
    exercises.cache_clear()


__all__ = ["archetype", "exercise", "exercises", "archetypes", "is_inquiry", "replacements", "reload", "yaml"]
