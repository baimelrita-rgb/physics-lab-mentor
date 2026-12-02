"""The run layer: station model, sources and the run engine (docs/21, section 4)."""
from __future__ import annotations

from pathlib import Path

import yaml

from .. import brains
from .engine import ActionError, RunEngine  # noqa: F401
from .model import ModelError, Point, StationModel  # noqa: F401
from .sources import RecordingSource, SimSource  # noqa: F401

SCENARIOS = Path(__file__).resolve().parents[4] / "content" / "brains" / "scenarios"


def scenario(scenario_id: str) -> dict:
    from .. import contracts
    p = contracts.DIRS["scenario"] / f"{scenario_id}.yaml"          # the one place content lives
    if not p.exists():
        raise KeyError(scenario_id)
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def sim(scenario_id: str, seed: int | None = None) -> SimSource:
    sc = scenario(scenario_id)
    return SimSource(brains.station(sc["station"]), sc, seed)


def _register():
    """Stage 2 brings these components to life (the registry says which are implemented)."""
    from .. import registry
    for kind in ("table", "expr", "table+expr"):
        registry.implement("model", kind, StationModel)
    for fault in ("zero", "offset", "scale", "missing", "stale", "freeze", "state", "couple"):
        registry.implement("fault", fault, SimSource)


_register()
