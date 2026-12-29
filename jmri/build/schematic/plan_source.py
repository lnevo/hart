"""The owner's AnyRail plan file (PLAN, named in plan.json) and the part of a plan that is the railroad, for every
script that reads a .any file."""

from __future__ import annotations

import math
import os
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

from hartlib.layout import paths, plan_file

LAYOUT = Path.home() / "Documents/Layout"
INPUTS = paths.LAYOUT_DATA / "schematic/inputs"
FACTS = plan_file.read()
PLAN = Path(os.environ.get("ANYRAIL_PLAN") or LAYOUT / FACTS.file)
PARTS = INPUTS / "parts.json"  # PLAN's parts list
SPOT_CM = 0.5
VERSION = re.compile(r"Version (\d+(?:\.\d+)*[a-z]?)\b")

Spot = tuple[float, float, float]


def plan_version(path: str | Path) -> str:
    """The plan's version: plan.json's for the file it names, else from the file name; ValueError when neither gives one."""
    name = Path(path).name
    if name == Path(FACTS.file).name:
        return FACTS.version
    m = VERSION.search(name)
    if not m:
        raise ValueError(
            f"{name}: no 'Version 5.3c' style plan version in the file name, and not the file of plan.json"
        )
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
