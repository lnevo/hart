"""make drift, spots: spot_assignments.csv against the Operations Pro tracks of each industry (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

from pathlib import Path

from drift_kinds.core import Kind, Side, compare, copy_path
from drift_kinds.industry import INDUSTRY_MASTER, OPS_LOCATIONS, STS_LOCATIONS, noted, ops_locations

import industry_facts

SPOT_MASTER = industry_facts.SPOTS
SPOT_FIELDS = {"spur": "trackType"}
SPOT_NOTE = (
    "one Operations Pro track per Usage of spot_assignments.csv, keyed industry_id/Usage (spot numbers are not in "
    "Operations Pro); a track of a location with no industry is keyed by the location's name"
)


def spot_sides(
    spots: Path = SPOT_MASTER,
    master: Path = INDUSTRY_MASTER,
    sts_locations: Path = STS_LOCATIONS,
    ops: Path = OPS_LOCATIONS,
) -> list[Side]:
    ops = copy_path(ops)
    _, found = ops_locations(master, sts_locations, ops)
    want = {f"{r['industry_id']}/{r['Usage']}": {"trackType": "Spur"} for r in industry_facts.assignments(spots)}
    tool = found[1] if found else None
    return noted(
        compare("spot", "Operations Pro tracks", ops, want, tool, SPOT_FIELDS), SPOT_NOTE, found[2] if found else None
    )


KIND = Kind("spot", spot_sides)
