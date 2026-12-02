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


def reload():
    archetypes.cache_clear()
    exercises.cache_clear()


__all__ = ["archetype", "exercise", "exercises", "archetypes", "is_inquiry", "reload", "yaml"]
