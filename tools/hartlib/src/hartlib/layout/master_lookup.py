"""How a message names a device master row. It reads the whole device master, so it is not in fact_rows."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .devices import Index


def master_at(path: Path, user_name: str, level: int | str, layer: str, index: Index | None = None) -> str:
    """A device master row as a message names it: the file that holds it and its key, "devices_field.csv: Switch 1
    (level 1, turnout)" for a row with the owner's cells, else the generated file (hartlib.layout.devices.Index.where; the
    master is two merged files, so a row has no line). A row the master at `path` does not hold (a caller's own) is
    named with `path`'s file. `index`: devices.index(path) when the caller already holds it (a reader that names
    every row loads the master once)."""
    from . import devices

    row = {"level": str(level), "layer": layer, "user_name": user_name}
    where = (index or devices.index(path)).where(row)
    return where if ": " in where else f"{where}: {devices.row_text(row)}"
