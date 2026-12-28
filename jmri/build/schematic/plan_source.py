"""The owner's AnyRail plan file and the part of it that is the railroad, for every script that reads the .any file
(plan_lengths.py, plan_routes.py, jmri/build/anyrail/levels_svg.py)."""

from __future__ import annotations

import math
import os
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

PLAN = Path(os.environ.get("ANYRAIL_PLAN") or Path.home() / "Documents/Layout/Lee Nevo Design Version 5.3c.any")
SPOT_CM = 0.5

Spot = tuple[float, float, float]


def railroad_parts(reader: ModuleType, parts: Sequence[Any], loose: Sequence[Spot] = ()) -> list[Any]:
    """The parts of the plan's largest connected piece, in file order, each with its own index. `parts` is the whole
    plan as `reader` (schematic.anyplan) reads it. reader.PlanError when another piece holds a turnout and `loose`
    has no spot (x, y, z in plan cm) at one of its track ends."""
    links, _free = reader.joins(parts)
    by_index = {p["index"]: p for p in parts}
    railroad, *others = reader.components(parts, links) or [[]]
    bad = []
    for piece in others:
        ends = [(e["x"], e["y"], e["z"]) for i in piece for e in by_index[i]["ends"]]
        turnouts = sum(len(by_index[i]["ends"]) > 2 for i in piece)
        if turnouts and not any(math.dist(spot, end) <= SPOT_CM for spot in loose for end in ends):
            names = ", ".join(f"T{i}" for i in sorted(piece))
            at = ", ".join(f"{v:.2f}" for v in ends[0])
            bad.append(f"{names} (parts: {len(piece)}, turnouts: {turnouts}, a track end at {at} cm)")
    if bad:
        raise reader.PlanError(f"pieces with turnouts are not joined to the railroad: {'; '.join(bad)}")
    keep = set(railroad)
    return [p for p in parts if p["index"] in keep]
