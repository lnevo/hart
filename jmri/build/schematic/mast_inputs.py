"""What HART gives the schematic plugin's mast rules (schematic.mast_rule, schematic.mast_plan; ADR-024): the length
that holds a train, the names of its intermediate and hidden masts, and the drawing with the way each switch faces."""

from __future__ import annotations

from collections.abc import Sequence

import plan_directions
from hartlib.layout import level_masts
from hartlib.layout.levels import LINE_CODES
from schematic.mast_plan import Line, Naming
from schematic.mast_rule import Drawn
from schematic.plan_tracks import Bands, Joined, Levels, Track

LONG_CM = 150.0
LAST_UNCODED = 98  # why: a three-digit name with no line code would read as a main or upper home mast
NAMING = Naming(
    lines={level: Line(code, None if code else LAST_UNCODED) for level, code in LINE_CODES.items()},
    scale_ratio=87.1,
    virtual=level_masts.bumper_name,
)


def drawn(bands: Bands, joined: Joined, found: Sequence[Track], levels: Levels) -> Drawn:
    return Drawn(bands, joined, found, levels, plan_directions.band_rails(bands, levels))
