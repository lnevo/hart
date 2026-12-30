"""The schematic's bands as plan_overrides.json gives them (title, level, height) and the Layout Editor band panels
named from them.

    python3 -m hartlib.layout.bands panel-names     the band panels' names, one per line, in panel order
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import layer_files
from .levels import ALL_LEVELS, either
from ..core.errors import FactsError

Place = tuple[int, float | None]  # (level, height): the height is the band's `below`, None for a band with none


def band_places(overrides: Mapping[str, Any]) -> dict[str, Place]:
    """{band title: (level, height)} of one section of plan_overrides.json: each `levels.bands` entry's name with its
    `level` and `below` (the cm its track lies under), or, for a one-band section, `level_title` with the section's
    own `level` and no height. FactsError for a band with no level, a level that is not 1, 2 or 3, a height that is
    not a number above 0, a title two bands share, two bands at one level and height, or a section that names no
    band."""
    entries = [
        (b.get("name"), b.get("level"), b.get("below"), f"levels.bands entry {b.get('name')!r}")
        for b in overrides.get("levels", {}).get("bands", ())
    ]
    if not entries and overrides.get("level_title"):
        entries = [(overrides["level_title"], overrides.get("level"), None, "level_title")]
    if not entries:
        raise FactsError("the plan overrides name no band (levels.bands, or level_title)")
    out: dict[str, Place] = {}
    at: dict[Place, str] = {}
    for name, level, height, what in entries:
        if not name:
            raise FactsError(f"{what}: no name")
        if type(level) is not int or level not in ALL_LEVELS:
            raise FactsError(f"{what} has level {level!r}, which is not {either()}")
        if height is not None and (type(height) not in (int, float) or not height > 0):
            raise FactsError(f"{what}: band {name!r} has height (below) {height!r}, which is not a number above 0")
        if name in out:
            raise FactsError(f"two bands are titled {name!r}")
        if (level, height) in at:
            raise FactsError(
                f"bands {at[(level, height)]!r} and {name!r} are both at level {level}, "
                f"{'height ' + format(height, 'g') if height is not None else 'no height'}"
            )
        at[(level, height)] = name
        out[name] = (level, height)
    return out


def panel_order(place: Place) -> tuple[int, float]:
    """The sort key of a band's panel: the levels up from the lowest, two bands of a level by their heights."""
    level, height = place
    return level, height or 0.0


def panel_name(title: str) -> str:
    """The Layout Editor panel of the band titled `title`: the title with each word capitalised ("Main Level")."""
    return " ".join(w[:1].upper() + w[1:] for w in title.split())


def panel_titles(data: Path = layer_files.SCHEMATIC) -> dict[str, str]:
    """{band panel name: its band's title} of every band of plan_overrides.json in `data`, in panel_order. FactsError
    on two bands whose panels would share a name, and as band_places stops."""
    whole = layer_files.read_file("plan_overrides", data)
    places: list[tuple[Place, str]] = []
    for sheet in (k for k in whole if not k.startswith("_")):
        places += [(place, title) for title, place in band_places(whole[sheet]).items()]
    out: dict[str, str] = {}
    for _place, title in sorted(places, key=lambda p: panel_order(p[0])):
        name = panel_name(title)
        if name in out:
            raise FactsError(f"bands {out[name]!r} and {title!r} both give the panel {name!r}")
        out[name] = title
    return out


def panel_names(data: Path = layer_files.SCHEMATIC) -> list[str]:
    """The names of the band panels tables.xml holds beside the full panel (jmri/build/schematic/band_panels.py)."""
    return list(panel_titles(data))


if __name__ == "__main__":
    if sys.argv[1:] != ["panel-names"]:
        sys.exit(__doc__)
    print("\n".join(panel_names()))
