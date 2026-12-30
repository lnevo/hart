"""Device master files, column values, row keys and roles (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, get_args

from . import paths
from . import places
from .device_rows import row_cells
from .levels import ALL_TEXTS, LevelText
from .railroad_facts import DEVICE_LIST, MASTER_COLUMNS, FactsError, MasterRow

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
# The scripts that write rows (the one list: a merge of builders changes only this; build_device_map.py writes
# every level's mast and head rows). Order is the order of rows
# within a (level, layer) after the hand-kept ones.
WRITERS = ("build_device_map.py", "panel_items.json")
# roles the two device maps leave out: a spare detector, a panel status bean, and a part (a block row with part_of: a
# piece of track inside another block: a JMRI block on its block's occupancy sensor, built by its level's builder, with
# no occupancy row or detector of its own)
OUT_OF_MAPS = ("spare", "panel_status", "part")
COLUMNS = MASTER_COLUMNS  # the file's header, in order (railroad_facts.MasterRow holds a row of them)
# The CATS disciplines a block row's cats_discipline may hold (owner's cell; hartlib.layout.occupancy_bindings gives the
# CATS desk builders the blocks that have one)
CATS_DISCIPLINES = ("CTC", "YARD")
# A row's start: its bean's state when the tables load, by layer (hartlib.layout.level_devices.START_ENUM gives the JMRI
# word); empty where JMRI's default stands
START = {"occupancy": ("inactive",), "turnout": ("closed", "thrown")}
# A row's key (ADR-033): its device ID on its level, so a rename changes no key. A field row's ID is the one its
# permanent number has now (hartlib.layout.permanent_numbers.with_ids, as it is read). A Store's level-less row
# has no ID and is keyed by ("", layer, user_name) instead (key_of). NAME_KEY is unique in the merged view too, and is
# how a message names a row (row_text).
KEY = ("level", "id")
RowKey = tuple[str, str] | tuple[str, str, str]  # key_of: (level, id), or ("", layer, user name) when level-less
NAME_KEY = ("level", "layer", "user_name")
# The columns of a keyed field row (the owner's cells, ADR-029's amendment): the cells a builder took from
# the master's previous rows before the split, so the owner's value lives in one place. On every level the builder
# makes each device's row from the plan and puts its field row's cells over it: a device with no
# field row keeps the generated values.
FIELD_COLUMNS = (
    "user_name",
    "role",
    "assignment",
    "cp",
    "system_name",
    "jmri_name",
    "node",
    "dcc",
    "jmri_comment",
    "trial_name",
    "notes",
    "detector",
    "stop",
    "layout_block",
    "cats_discipline",
)
# A field row with a level also holds its layer, which must be its generated row's (merge checks it): it orders the
# file and tells a reader what the row is. Its number and position say which device it is, and give its id
# (hartlib.layout.permanent_numbers.with_ids).
FIELD_HELD = ("layer", "number", "position")
# In a field jmri_comment, where the builder puts the detector's wiring.csv text ("occupancy Block 4-2 / M2S401"): the
# owner keeps the words around it, wiring.csv the pin, so a moved pin changes no hand file. The merged cell is the
# generated one, which must be the field text with the mark filled in (merge checks it).
OCCUPANCY_MARK = "{occupancy}"
OCCUPANCY_TEXT = r"occupancy Block \d+-\d+ / M2S\d+"
LIST = DEVICE_LIST  # the separator of a list column (blocks, protects, a line block's cp)

# A turnout row's id by its role (hartlib.layout.device_ids.switch_id, dcc_id): the switch number it names, with no leading
# zero, so places.of finds its switch in the lists (places.SWITCH_ID matches both forms)
TURNOUT_IDS = {"turnout": re.compile(r"switch:[1-9]\d*"), "lcc_alias": re.compile(r"dcc:[1-9]\d*")}


# The master or its dictionary cannot stand as it is, or a write would break it: a facts problem like any other, so
# the one error type of the facts readers (railroad_facts.FactsError). The name stays for the callers that catch it;
# `except DevicesError` and `except FactsError` catch the same faults, those of hartlib.layout.places among them.
DevicesError = FactsError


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
        devices_generated.csv is one of a pair: DevicesError when devices_field.csv is not beside it. A path of any
        other name is a one-file copy (a test's or a check's, one_file_copy), which holds every cell."""
        if source is None:
            return Files.here()
        if isinstance(source, Files):
            return source
        path = Path(source)
        beside = path.parent / FIELD_FILE
        if path.name == GENERATED_FILE:
            if not beside.is_file():
                raise DevicesError(
                    f"{path}: {FIELD_FILE} is missing beside it (the master is the pair; a one-file "
                    f"copy has another name, such as {ONE_FILE})"
                )
            return Files(path, path.parent / "devices.columns.csv", beside)
        return Files(path, path.parent / "devices.columns.csv", None)

    def but(self, **changes: Any) -> Files:  # dataclasses.replace's keyword arguments: field names
        return replace(self, **changes)


def places_of(source: Files | Path | str | None = None) -> places.Table:
    """The places a master's cp cells are read and written by: those of the stations.csv and interlockings.csv beside
    `source` (places.lists_beside: a copy's own lists), else the repo's."""
    return places.table(places.lists_beside(source))


def key_of(row: MasterRow | Mapping[str, str]) -> RowKey:
    """A row's (a MasterRow's, or a row of the master's text) key in both files: (level, id) (KEY) for a row with a
    level, ("", layer, user name) for a Store's level-less row, which has no id."""
    r = row_cells(row)
    return (r["level"], r["id"]) if r["level"] else ("", r["layer"], r["user_name"])


def name_key(row: MasterRow | Mapping[str, str]) -> tuple[str, str, str]:
    """A row's name key (NAME_KEY): level, layer, user name; unique in the merged view."""
    r = row_cells(row)
    return (r["level"], r["layer"], r["user_name"])


def key_text(key: tuple[str, ...]) -> str:
    """A key as a message names it: a name key "Track 12 (level 1, block)", or "X (no level, turnout)" for a Store's
    device; an ID key (KEY) "id 'os:19' (level 1)"."""
    if len(key) == 2:
        return f"id {key[1]!r} (level {key[0]})"
    level, layer, name = key
    return f"{name} ({'level ' + level if level else 'no level'}, {layer})"


def row_text(row: MasterRow | Mapping[str, str]) -> str:
    """A row as a message names it: its name key's text (key_text), "Track 12 (level 1, block)"."""
    return key_text(name_key(row))


def row_rank(row: Mapping[str, str]) -> tuple[int, int, int]:
    """A row's place: by level (a level-less row after every level), layer, then hand-kept rows before each writer's."""
    writer = row["written_by"]
    level = LEVELS.index(row["level"]) if row["level"] else len(LEVELS)
    return (level, LAYERS.index(row["layer"]), 0 if not writer else 1 + WRITERS.index(writer))


def cp_list(row: Mapping[str, str]) -> list[str]:
    """The places a row's cp names: one control point, or, for a line block (LINE_ROLES) and its sensor, the stations
    or control points it joins (LIST separated); [] when it has none."""
    return [p for p in row["cp"].split(LIST) if p]


def column_file(column: str) -> str:
    """Which file may hold `column` on a row with a level: "field" for the key and FIELD_COLUMNS (the owner's cell
    in devices_field.csv when the row has a field row, else the builder's), "generated" for the rest (the builders'
    alone). A Store's level-less row holds every column in the field file."""
    return "field" if column in KEY + FIELD_HELD + FIELD_COLUMNS else "generated"


# ---------------------------------------------------------------- a device's kind, from its row


def row_role(row: MasterRow | Mapping[str, str], where: str = "the device master") -> str:
    """The role column of `row` (ROLES). DevicesError naming `where` (a file and line, else "the device master") and
    the row when its role is missing or empty: a reader asks the row what a device is, not its name (hand-off row 8)."""
    role = (cells := row_cells(row)).get("role", "")
    if not role:
        raise DevicesError(
            f"{where}: {cells.get('layer', '?')} {cells.get('user_name', '?')!r} has no role "
            f"(one of {', '.join(ROLES)})"
        )
    return role


def is_os(row: MasterRow | Mapping[str, str], where: str = "the device master") -> bool:
    """Whether a block or occupancy row is the block through a switch's points (OS_ROLES), by its role."""
    return row_role(row, where) in OS_ROLES


def is_unplaced(row: MasterRow | Mapping[str, str]) -> bool:
    """A device not on the layout yet: added in PanelPro, kept as its Store beans in jmri_bean, with no level until the
    owner gives its details."""
    return row.level is None if isinstance(row, MasterRow) else not row["level"]


def check_rows(rows: Iterable[Mapping[str, str]], where: str = "the device master") -> None:
    """The master's invariants; DevicesError listing every problem (a row is named by its key: name, level and
    layer, never a line, as the merged view is two files). Run on every load and after every write. The steps are in
    hartlib.layout.device_row_checks."""
    from . import device_row_checks  # it reads this module

    device_row_checks.check_rows(rows, where)
