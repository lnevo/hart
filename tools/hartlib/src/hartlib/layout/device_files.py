"""The device master's files and the values its columns take. It reads no rows, so any module may import it at the top.

hartlib.layout.device_schema and hartlib.layout.devices re-export every name here; code outside hartlib asks devices.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, get_args

from . import paths
from ..core.errors import FactsError
from .levels import ALL_TEXTS, LevelText

# The one place the master's file names and paths are written (T6a): every other module asks for them here, and
# factory/audit/check_devices_one_path.py fails on any tracked .py outside hartlib that names a file itself.
# MASTER is the generated file, a reader's handle on the pair: load(MASTER) merges the field file beside it.
GENERATED_FILE = "devices_generated.csv"  # every row the builders make (WRITERS), written by them alone
FIELD_FILE = "devices_field.csv"  # the owner's cells, keyed by KEY, and the Store's level-less devices
MASTER_FILE = GENERATED_FILE
ONE_FILE = "devices.csv"  # the one-file master's name: a test's or a check's copy (one_file_copy)
MASTER = paths.LAYOUT_DATA / MASTER_FILE
FIELD = paths.LAYOUT_DATA / FIELD_FILE

LEVELS: tuple[LevelText, ...] = ALL_TEXTS  # the master's level column: text (hartlib.layout.levels)
Layer = Literal["turnout", "fb", "block", "occupancy", "mast", "head", "sensor"]
LAYERS: tuple[Layer, ...] = get_args(Layer)  # also the order within a level
Assignment = Literal["field", "virtual", "none", "spare"]
ASSIGNMENTS: tuple[Assignment, ...] = get_args(Assignment)
# the roles of a line block (and its occupancy sensor): a block between switches, whose cp is a list of the places it
# joins (build_device_map.line_cp); every other device sits in one control point at most
LINE_ROLES = ("track", "helix", "part", "loop_half", "spur")
# the roles of a block through a switch's points (and its occupancy sensor): an OS block, or a corner of a double
# crossover; readers test these (is_os, Index.is_os), never an "OS Switch " prefix
OS_ROLES = ("os", "xover_corner")
Role = Literal[
    "turnout",
    "lcc_alias",
    "fb",
    "os",
    "xover_corner",
    "track",
    "spur",
    "loop_half",
    "helix",
    "home",
    "intermediate",
    "hidden",
    "head",
    "spare",
    "panel_status",
    "part",
]
ROLES: tuple[Role, ...] = get_args(Role)
# roles the two device maps leave out: a spare detector, a panel status bean, and a part (a block row with part_of: a
# piece of track inside another block: a JMRI block on its block's occupancy sensor, built by its level's builder, with
# no occupancy row or detector of its own)
OUT_OF_MAPS = ("spare", "panel_status", "part")
# The CATS disciplines a block row's cats_discipline may hold (owner's cell; hartlib.layout.occupancy_bindings gives the
# CATS desk builders the blocks that have one)
CATS_DISCIPLINES = ("CTC", "YARD")
# A row's start: its bean's state when the tables load, by layer (hartlib.layout.level_devices.START_ENUM gives the JMRI
# word); empty where JMRI's default stands
START = {"occupancy": ("inactive",), "turnout": ("closed", "thrown")}


def master_path(data: Path | None = None) -> Path:
    """The master's path (the generated file, a reader's handle on the pair): MASTER, or the one under a data folder
    `data` (Sources.under(root), a test's temp dir)."""
    return MASTER if data is None else Path(data) / MASTER_FILE


def field_path(data: Path | None = None) -> Path:
    """The field file's path: FIELD, or the one under a data folder `data`."""
    return FIELD if data is None else Path(data) / FIELD_FILE


@dataclass(frozen=True)
class Files:
    """The master (the generated file), its dictionary and the field file; tests point them at a copy. `field` None
    is a copy with no field file: its master holds every cell (a test's one-file master)."""

    master: Path
    dictionary: Path
    field: Path | None = None

    @staticmethod
    def under(data: Path) -> Files:
        """The files as they sit under a data folder (jmri/layouts/hart/data): one root, so a test or a script that
        points it elsewhere moves every file together and cannot write the repo's."""
        return Files(master_path(data), Path(data) / "devices.columns.csv", field_path(data))

    @staticmethod
    def here() -> Files:
        return Files.under(paths.LAYOUT_DATA)

    @staticmethod
    def of(source: Files | Path | str | None) -> Files:
        """The Files a reader's `source` names: None the repo's, a Files itself, or a master's path. A path named
        devices_generated.csv is one of a pair: FactsError when devices_field.csv is not beside it. A path of any
        other name is a one-file copy (a test's or a check's, one_file_copy), which holds every cell."""
        if source is None:
            return Files.here()
        if isinstance(source, Files):
            return source
        path = Path(source)
        beside = path.parent / FIELD_FILE
        if path.name == GENERATED_FILE:
            if not beside.is_file():
                raise FactsError(
                    f"{path}: {FIELD_FILE} is missing beside it (the master is the pair; a one-file "
                    f"copy has another name, such as {ONE_FILE})"
                )
            return Files(path, path.parent / "devices.columns.csv", beside)
        return Files(path, path.parent / "devices.columns.csv", None)

    def but(self, **changes: Any) -> Files:  # dataclasses.replace's keyword arguments: field names
        return replace(self, **changes)
