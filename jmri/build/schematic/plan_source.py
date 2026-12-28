"""The owner's AnyRail plan files (PLAN: 5.6I, the lower level; MAIN_PLAN: 5.3c, the levels above while
inputs/main_parts.json is there, else PLAN) and the part of a plan that is the railroad, for every script that reads a .any file."""

from __future__ import annotations

import math
import os
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

from hartlib.layout import paths

LAYOUT = Path.home() / "Documents/Layout"
INPUTS = paths.LAYOUT_DATA / "schematic/inputs"
PLAN = Path(os.environ.get("ANYRAIL_PLAN") or LAYOUT / "Working Schematic/5.6I/plan/HART-56I-Track.any")
PARTS = INPUTS / "parts.json"  # PLAN's parts list
TWO_PLANS = (INPUTS / "main_parts.json").exists()  # deleted when every level is on PLAN
MAIN_PARTS = INPUTS / "main_parts.json" if TWO_PLANS else PARTS
MAIN_PLAN = (
    Path(os.environ.get("ANYRAIL_MAIN_PLAN") or LAYOUT / "Lee Nevo Design Version 5.3c.any") if TWO_PLANS else PLAN
)
SPOT_CM = 0.5
VERSION = re.compile(r"Version (\d+(?:\.\d+)*[a-z]?)\b")
VERSION_OF = {"HART-56I-Track.any": "5.6I"}  # the plan files whose name does not spell the version out

Spot = tuple[float, float, float]


def plan_version(path: str | Path) -> str:
    """The plan's version, from its file name; ValueError when the name does not give one."""
    name = Path(path).name
    if name in VERSION_OF:
        return VERSION_OF[name]
    m = VERSION.search(name)
    if not m:
        raise ValueError(f"{name}: no 'Version 5.3c' style plan version in the file name, and not in VERSION_OF")
    return m.group(1)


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
