"""The Layout Editor band panel of a level (hartlib.layout.bands)."""

from __future__ import annotations

from pathlib import Path

from . import bands, layer_files
from ..core.errors import FactsError


def panel_of(level: int, data: Path = layer_files.SCHEMATIC) -> str:
    """The panel of the one band `level` has in plan_overrides.json; FactsError when it has none or several."""
    whole = layer_files.read_file("plan_overrides", data)
    found = [
        bands.panel_name(title)
        for sheet in whole
        if not sheet.startswith("_")
        for title, (at, _height) in bands.band_places(whole[sheet]).items()
        if at == level
    ]
    if len(found) != 1:
        raise FactsError(f"level {level} has {len(found)} band panels ({', '.join(found) or 'none'}), expected one")
    return found[0]
