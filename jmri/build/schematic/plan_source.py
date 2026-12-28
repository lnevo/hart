"""The owner's AnyRail plan file and the part of it that is the railroad, for every script that reads the .any file
(plan_lengths.py, plan_routes.py, jmri/build/anyrail/levels_svg.py)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

# Private, never committed. The ANYRAIL_PLAN environment variable overrides the default.
PLAN = Path(os.environ.get("ANYRAIL_PLAN") or Path.home() / "Documents/Layout/Lee Nevo Design Version 5.3c.any")


def railroad_parts(reader: ModuleType, parts: Sequence[Any]) -> list[Any]:
    """The parts of the largest connected piece of the plan, in file order, each with its own index. `parts` is the
    whole plan as `reader` (the plugin's schematic.anyplan) reads it. Loose pieces are not the railroad."""
    links, _free = reader.joins(parts)
    keep = set(max(reader.components(parts, links), key=len, default=()))
    return [p for p in parts if p["index"] in keep]
