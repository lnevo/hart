"""The railroad's fact files read strictly into typed objects (hartlib.layout.railroad has the layers and the rules)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from collections.abc import Iterable

from . import layer_files
from . import paths
from . import permanent_numbers
from . import places
from . import tables
from . import level_masts
from ..core.errors import FactsError, HartlibError
from .device_rows import DEVICE_LIST, MASTER_COLUMNS, DeviceRow, MasterRow, device_list, row_cells  # noqa: F401
from .levels import ALL_LEVELS, LOWER, LOWER_TEXT, MAIN_UPPER, Level, parse_level

# The fact readers kept in modules of their own; their names are this module's too, so a caller reads every fact
# file through hartlib.layout.railroad_facts.
from .fact_rows import (
    _int as _int,
    _level as _level,
    _where as _where,
    natural as natural,
    read_rows as read_rows,
)
from .master_lookup import master_at as master_at
from .switch_rows import (
    HAND_SOURCES as HAND_SOURCES,
    HANDS as HANDS,
    HALF_OS_ID as HALF_OS_ID,
    LABEL_COLUMNS as LABEL_COLUMNS,
    LEG_IDS as LEG_IDS,
    OS_BLOCK as OS_BLOCK,
    LOWER_LEVEL_ONLY as LOWER_LEVEL_ONLY,
    SWITCH_COLUMNS as SWITCH_COLUMNS,
    SWITCH_OPTIONAL as SWITCH_OPTIONAL,
    SWITCH_WIDE as SWITCH_WIDE,
    LocalSwitch as LocalSwitch,
    SwitchNames as SwitchNames,
    SwitchRow as SwitchRow,
    local_switches as local_switches,
    read_local_switches as read_local_switches,
    read_switch_rows as read_switch_rows,
    switch_groups as switch_groups,
    switch_names as switch_names,
)
from .station_facts import (
    DESK_CODE as DESK_CODE,
    STATION_COLUMNS as STATION_COLUMNS,
    STATION_GROUP_COLUMNS as STATION_GROUP_COLUMNS,
    STATION_NO_TRACKS as STATION_NO_TRACKS,
    STATION_OPTIONAL as STATION_OPTIONAL,
    DeskArea as DeskArea,
    HalfLetters as HalfLetters,
    Station as Station,
    desk_areas as desk_areas,
    half_text as half_text,
    nested_own_areas as nested_own_areas,
    os_label as os_label,
    read_desk_areas as read_desk_areas,
    read_stations as read_stations,
    station_group_rows as station_group_rows,
    station_tracks as station_tracks,
)
from .plan_facts import (
    TRACK_LABELS as TRACK_LABELS,
    HelixTrack as HelixTrack,
    PlanOverrides as PlanOverrides,
    read_helix_tracks as read_helix_tracks,
    read_plan_overrides as read_plan_overrides,
    track_labels as track_labels,
)
from .device_map_facts import (
    DETECTORS as DETECTORS,
    DEVICE_COLUMNS as DEVICE_COLUMNS,
    DEVICE_FACTS as DEVICE_FACTS,
    DEVICE_LAYERS as DEVICE_LAYERS,
    MAST_DIRS as MAST_DIRS,
    NAME_LAYERS as NAME_LAYERS,
    DeviceMap as DeviceMap,
    check_virtual_names as check_virtual_names,
    device_facts as device_facts,
    read_device_map as read_device_map,
    turnout_switch as turnout_switch,
)

LAYERS = ("inputs", "hands", "device_map", "masts", "tables")
WRITERS = {
    "hands": "jmri/build/schematic/build_hands.py",
    "device_map": "jmri/build/schematic/build_device_map.py",
    "masts": "jmri/build/schematic/build_masts.py",
    "tables": "jmri/build/schematic/build_tables.py (or a PanelPro Store)",
}
LEVEL_NUMBERS = MAIN_UPPER  # main and upper: the levels of the schematic's main_upper files
LOWER_LEVEL = LOWER_TEXT  # the lower level: the level of its rows (read_lower_level_rows) and their device views
YES = {"yes": True, "no": False}
UNIQUE_HARDWARE = ("turnout", "fb", "occupancy", "head")  # layers whose hardware is one device's alone


class LayerError(HartlibError, RuntimeError):
    """A builder asked for a layer the pipeline writes after it (see the module text)."""


# ---------------------------------------------------------------- where the files are


@dataclass(frozen=True)
class Sources:
    """The files the facts are read from. Railroad() uses this checkout's; tests point `under` a copy."""

    switches: Path
    devices: Path
    interlockings: Path
    lcos_nodes: Path
    plan_overrides: Path
    block_lengths: Path
    masts: Path
    tables: Path
    stations: Path

    @classmethod
    def under(cls, data: Path = paths.LAYOUT_DATA, tables_xml: Path | None = None) -> Sources:
        """The files at their places under a data folder laid out as jmri/layouts/hart/data/ is."""
        from . import devices  # devices imports this module, so the import waits for the call

        s = data / "schematic"
        return cls(
            switches=data / "switches.csv",
            devices=devices.master_path(data),
            interlockings=s / "interlockings.csv",
            lcos_nodes=s / "lcos_nodes.csv",
            plan_overrides=layer_files.path("plan_overrides", s),
            block_lengths=data / BLOCK_LENGTHS_NAME,
            masts=s / level_masts.PATH.name,
            tables=paths.TABLES_XML if tables_xml is None else tables_xml,
            stations=s / "stations.csv",
        )

    def but(self, **changes: Path) -> Sources:
        """These sources with some files swapped (a builder's patched path, a test's copy)."""
        return replace(self, **changes)


# ---------------------------------------------------------------- inputs: the lower level's rows of the device master


@dataclass(frozen=True)
class LowerLevelDevice:
    """A lower level (level 1) row of the device master in one of NAME_LAYERS, in the master's own columns."""

    line: int
    layer: str
    user_name: str
    role: str = ""
    assignment: str = ""
    system_name: str = ""
    jmri_name: str = ""
    node: str = ""
    cp: str = ""
    dcc: str = ""
    notes: str = ""


@dataclass(frozen=True)
class LowerLevelDevices:
    path: Path
    rows: tuple[LowerLevelDevice, ...]

    @cached_property
    def by_name(self) -> dict[tuple[str, str], LowerLevelDevice]:
        """(layer, user name) -> its row."""
        return {(r.layer, r.user_name): r for r in self.rows}

    def names(self, layer: str) -> set[str]:
        return {name for lay, name in self.by_name if lay == layer}


LOWER_LEVEL_COLUMNS = (
    "layer",
    "user_name",
    "role",
    "assignment",
    "system_name",
    "jmri_name",
    "node",
    "cp",
    "dcc",
    "notes",
)


def read_lower_level_rows(path: Path) -> list[tuple[int, dict[str, str]]]:
    """(line, row) of the lower level's rows of the device master in NAME_LAYERS (LOWER_LEVEL_COLUMNS, values stripped),
    in master order, unchecked beyond the master's own checks (read_lower_level_devices checks them); a turnout's cp is
    places.of's."""
    from . import devices

    lists = places.lists_beside(path)  # a copy's turnouts take the copy's switch lists
    rows = [
        (n, r.cells() | {"cp": devices.place(r, lists)})
        for n, r in enumerate(devices.load(path), 2)
        if r.level_cell == LOWER_LEVEL and r.layer in NAME_LAYERS
    ]
    return [(n, {c: cells[c].strip() for c in LOWER_LEVEL_COLUMNS}) for n, cells in rows]


def read_lower_level_devices(path: Path, rows: list[tuple[int, dict[str, str]]] | None = None) -> LowerLevelDevices:
    """The lower level's rows of the device master at `path` (or its `rows`, read_lower_level_rows, which keeps
    NAME_LAYERS only), every row checked. Stops on an empty user name or a DCC address that is not a number (the
    master's own check holds the keys unique)."""
    out = []
    for line, r in read_lower_level_rows(path) if rows is None else rows:
        where = master_at(path, r["user_name"], LOWER_LEVEL, r["layer"])
        if not r["user_name"]:
            raise FactsError(f"{where}: user_name is empty")
        if r["dcc"] and not r["dcc"].isdigit():
            raise FactsError(f"{where}: dcc is a number or blank, not {r['dcc']!r}")
        out.append(LowerLevelDevice(line=line, **r))
    return LowerLevelDevices(path, tuple(out))


# ---------------------------------------------------------------- inputs: switches.csv, every level's switches (ADR-021)


@dataclass(frozen=True)
class Leg:
    os_block: str
    closed: str
    thrown: str
    os_id: str = ""  # its OS block's device ID (switches.csv os_id): a crossover half's letter is keyed by it


@dataclass(frozen=True)
class Switch:
    """A lower level switch (its level 1 rows of switches.csv: the first row's whole-switch columns and hand, and every
    row's legs) with, from its turnout row in the device master (the lower level's "Switch <n>"), its hardware
    (system_name), DCC address and control point."""

    number: int
    level: Level
    le_ident: str
    cats_inverted: bool
    ctc_is: int
    ctc_signals: bool
    legs: tuple[Leg, ...] = ()
    hand: str = ""
    hardware: str = ""
    dcc: str = ""
    cp: str = ""

    @property
    def turnout(self) -> str:
        """JMRI turnout user name, also the public name."""
        return f"Switch {self.number}"

    @property
    def os_blocks(self) -> tuple[str, ...]:
        """The first is the primary OS: Layout Editor blockname and first CTC OS sensor."""
        return tuple(leg.os_block for leg in self.legs)

    @property
    def uss_slot(self) -> int:
        """USS CTC lever column: plate N sits in column (N - 1) / 2."""
        return (self.number - 1) // 2


def _yes(value: str, where: str) -> bool:
    if value not in YES:
        raise FactsError(f"{where}: expected yes or no, got {value!r}")
    return YES[value]


def switch_turnouts(
    devices_csv: Path, rows: list[tuple[int, dict[str, str]]] | None = None, numbers: Iterable[int] = ()
) -> dict[int, dict[str, str]]:
    """Switch number -> the lower level's turnout row "Switch <n>" of the device master (read_lower_level_rows), for the
    switches `numbers`. Only those rows are looked at; a fault of another row (an unknown layer, a bad DCC address:
    read_lower_level_devices) is the railroad-facts check's to report. A bad row ANYWHERE in the master stops the load
    first (hartlib.layout.devices.load checks the whole file, naming its line and row). Stops on a switch with two rows."""
    want = {f"Switch {n}": n for n in numbers}
    out: dict[int, dict[str, str]] = {}
    for _line, r in read_lower_level_rows(devices_csv) if rows is None else rows:
        n = want.get(r["user_name"])
        if n is None or r["layer"] != "turnout":
            continue
        if n in out:
            raise FactsError(
                f"{master_at(devices_csv, r['user_name'], LOWER_LEVEL, 'turnout')}: two rows "
                f"are both the turnout Switch {n}"
            )
        out[n] = r
    return out


def lower_level_switches(
    rows: list[SwitchRow],
    path: Path,
    devices_csv: Path,
    lower_level_rows: list[tuple[int, dict[str, str]]] | None = None,
) -> dict[int, Switch]:
    """Switch number -> Switch of the rows keyed by their OS block (SwitchRow.by_os, read_switch_rows of `path`;
    the lower level's today: the switches bound to the live panels, desks and USS board), in file order; hardware
    (system_name), DCC address and control point from each switch's turnout row of `devices_csv` (switch_turnouts;
    `lower_level_rows` when the caller read them already). Stops on a switch whose first row lacks a whole-switch
    column, or a USS lever given twice."""
    groups = {n: rs for n, rs in switch_groups(rows, ALL_LEVELS).items() if rs[0].by_os}
    names = switch_turnouts(devices_csv, lower_level_rows, groups)
    out: dict[int, Switch] = {}
    lever: dict[int, tuple[int, int]] = {}
    for n, rs in groups.items():
        first = rs[0]
        where = f"{_where(path, first.line)} (Switch {n})"
        missing = [c for c in ("le_ident", "cats_inverted", "ctc_is", "ctc_signals") if not getattr(first, c)]
        if missing:
            raise FactsError(f"{where}: a lower level switch's first row gives {', '.join(missing)}")
        ctc_is = _int(first.ctc_is, where, "ctc_is")
        if ctc_is in lever:
            line, other = lever[ctc_is]
            raise FactsError(
                f"{path.name} lines {line} (Switch {other}) and {first.line} (Switch {n}) both use USS lever IS{ctc_is}"
            )
        lever[ctc_is] = (first.line, n)
        nm = names.get(n, {})
        out[n] = Switch(
            number=n,
            level=first.level,
            le_ident=first.le_ident,
            cats_inverted=_yes(first.cats_inverted, where),
            ctc_is=ctc_is,
            ctc_signals=_yes(first.ctc_signals, where),
            legs=tuple(Leg(r.os_block, r.closed_leg, r.thrown_leg, r.os_id) for r in rs),
            hand=first.hand,
            hardware=nm.get("system_name", ""),
            dcc=nm.get("dcc", ""),
            cp=nm.get("cp", ""),
        )
    return out


def read_switches(
    path: Path, devices_csv: Path, lower_level_rows: list[tuple[int, dict[str, str]]] | None = None
) -> dict[int, Switch]:
    """The lower level switches of switches.csv (lower_level_switches of read_switch_rows). Line numbers in errors count
    the header as 1."""
    return lower_level_switches(read_switch_rows(path), path, devices_csv, lower_level_rows)


# ---------------------------------------------------------------- inputs: main and upper control points and nodes


@dataclass(frozen=True)
class Interlocking:
    """An interlocking, the signal rule's control point (interlockings.csv): a group of switches
    whose home signals govern the routes between them. The lower level's are named by place (Brick, Barn); main and
    upper's are "CP <lowest switch>", which are also their control points on the drawings and desks. `area` is the LCOS
    node area of a main or upper interlocking; the lower level leaves it blank, since its areas and desk groups are the
    desk areas of stations.csv (read_desk_areas). `no_train`: the tracks inside it, each by the pair of its switches,
    that the owner says hold no train however long, so the mast rule puts no home mast at their ends
    (no_train_pairs)."""

    line: int
    level: Level
    name: str
    switches: tuple[str, ...]
    area: str
    notes: str = ""
    no_train: tuple[frozenset[str], ...] = ()


def read_interlockings(path: Path, levels: Iterable[int] = ALL_LEVELS) -> list[Interlocking]:
    """The interlockings of `levels` in file order (the whole file is checked whatever `levels` asks for). Stops on a
    level that is not 1, 2 or 3, an interlocking with no switches, a name given twice on one level, a switch in two
    interlockings of one level, a main or upper interlocking with no area or a lower level one with an area."""
    out: list[Interlocking] = []
    seen: dict[tuple[int, str], str] = {}  # (level, switch) -> its interlocking
    names: set[tuple[int, str]] = set()
    rows = read_rows(path, ("level", "interlocking", "switches", "area"), optional=("notes", "no_train"))
    for line, r in permanent_numbers.filled_rows(path, rows):
        where = _where(path, line)
        level = parse_level(r["level"], where)
        name = r["interlocking"]
        sw = tuple(s.strip() for s in r["switches"].split(",") if s.strip())
        if not sw or not all(s.isdigit() for s in sw):
            raise FactsError(f"{where} ({name}): switches is a list of switch numbers, not {r['switches']!r}")
        if level != LOWER:
            name = name or places.control_point_name(sw)
        if not name or (level, name) in names:
            raise FactsError(f"{where}: an interlocking is named, once per level; {name!r} is not")
        names.add((level, name))
        for s in sw:
            if (level, s) in seen:
                raise FactsError(f"{where}: switch {s} is in {seen[(level, s)]} and {name}")
            seen[(level, s)] = name
        if level == LOWER and r["area"]:
            raise FactsError(
                f"{where} ({name}): a lower level interlocking has no area (stations.csv's desk codes give the lower "
                "level's)"
            )
        if level != LOWER and not r["area"]:
            raise FactsError(f"{where} ({name}): no area (the LCOS node area of a main or upper interlocking)")
        pairs = _no_train(r["no_train"], sw, f"{where} ({name})")
        if pairs and level != LOWER:
            raise FactsError(
                f"{where} ({name}): no_train is for the lower level; the main and upper mast plan does not read it"
            )
        if level in levels:
            out.append(Interlocking(line, level, name, sw, r["area"], r["notes"], pairs))
    return out


def _no_train(cell: str, switches: tuple[str, ...], where: str) -> tuple[frozenset[str], ...]:
    """The no_train cell's switch pairs ("1-5;7-9"), each two different switches of the interlocking. FactsError
    naming `where` otherwise."""
    out: list[frozenset[str]] = []
    for part in (x.strip() for x in cell.split(";") if x.strip()):
        ends = tuple(x.strip() for x in part.split("-"))
        if len(ends) != 2 or ends[0] == ends[1] or not set(ends) <= set(switches):
            raise FactsError(
                f"{where}: no_train is pairs of two of its switches joined by - ({'-'.join(switches[:2])}),"
                f" separated by ;, not {part!r}"
            )
        out.append(frozenset(ends))
    return tuple(out)


def no_train_pairs(interlockings: Iterable[Interlocking]) -> frozenset[frozenset[str]]:
    """Every track of `interlockings` the owner says holds no train, by its pair of switch numbers."""
    return frozenset(p for i in interlockings for p in i.no_train)


# ---------------------------------------------------------------- inputs: block lengths and lower level masts

# block_lengths.csv: each block's plan length, with block_lengths_measured.csv beside it (hartlib.layout.block_lengths
# reads both: the plan length and the operating length).
BLOCK_LENGTHS_NAME = "block_lengths.csv"


@dataclass(frozen=True)
class Mast:
    """A mast's level, name and blocks, from schematic/masts.csv (hartlib.layout.level_masts; protects ";" separated)."""

    line: int
    level: Level
    mast: str
    facing: str
    protects: tuple[str, ...]
    system_name: str = ""  # "IF$vsm:..." for a hidden virtual mast


def read_masts(path: Path, *, levels: tuple[int, ...] | None = None) -> list[Mast]:
    """masts.csv's rows of `levels` (every level when None) as Mast (hartlib.layout.level_masts.read checks the file)."""
    return [
        Mast(
            r["line"],
            r["level"],
            r["mast"],
            r["facing"],
            tuple(b for b in r["protects"].split(";") if b),
            r["system_name"],
        )
        for r in level_masts.read(path, levels=levels)
    ]


# ---------------------------------------------------------------- hands (build_hands.py)


@dataclass(frozen=True)
class Hand:
    line: int
    switch: str  # the schematic label: "107", or a crossover half "101A"
    hand: str  # L or R
    source: str = ""  # the row's hand_source: plan (build_hands.py) or owner


def switch_number(label: str) -> str:
    """The switch number of a schematic label: "129A" -> "129", "223*" -> "223"."""
    return re.sub(r"[AB]$", "", (label or "").rstrip("*"))


def hands(rows: list[SwitchRow]) -> dict[str, Hand]:
    """{label: Hand} of the rows of switches.csv keyed by their half (main and upper's; read_switch_rows) that give a
    hand; `source` is the row's hand_source (plan or owner)."""
    return {r.half: Hand(r.line, r.half, r.hand, r.hand_source) for r in rows if not r.by_os and r.hand}


def read_hands(path: Path) -> dict[str, Hand]:
    return hands(read_switch_rows(path))


# ---------------------------------------------------------------- tables.xml


@dataclass
class TablesNames:
    """The beans of a tables file by user name: turnouts, sensors and masts (user -> system), and block names."""

    root: ET.Element
    turnouts: dict[str, str]
    sensors: dict[str, str]
    masts: dict[str, str]
    blocks: set[str]


def read_tables(path: Path) -> TablesNames:
    """The tables file's beans by user name; FactsError naming the file when it cannot be read or parsed, or when
    two beans of one type share a user name (a name check would pass on either of them)."""
    try:
        root = tables.read(path)
    except (OSError, ET.ParseError) as exc:
        raise FactsError(f"{path}: cannot read it as a tables file ({exc})") from exc

    def by_user(kind: str, beans: Iterable[ET.Element]) -> dict[str, str]:
        # A bean with no system name cannot be told apart from another, so it neither counts as a twin nor hides one.
        out: dict[str, str] = {}
        for b in beans:
            user, system = tables.user_name(b), tables.system_name(b)
            if not user:
                continue
            if not system:
                out.setdefault(user, "")
                continue
            if out.get(user) not in (None, "", system):
                raise FactsError(f"{path}: two {kind}s have the user name {user!r}: {out[user]} and {system}")
            out[user] = system
        return out

    # Every <block> form: JMRI writes each block twice (names only, then in full), and a block may exist only bare.
    by_user("block", tables.section(root, "blocks", "block"))
    return TablesNames(
        root,
        by_user("turnout", tables.turnouts(root)),
        by_user("sensor", tables.sensors(root)),
        by_user("mast", tables.masts(root)),
        {tables.user_name(b) or tables.system_name(b) for b in tables.blocks(root)},
    )


# ---------------------------------------------------------------- the railroad


@dataclass(frozen=True)
class MainUpperSwitch:
    """A main or upper switch: in a control point (cp) or in none (a local switch of switches.csv, `wired` its
    owner's exception: LocalSwitch.wired)."""

    number: str
    level: int
    area: str
    cp: str = ""
    notes: str = ""
    wired: bool = False


def join_main_upper(
    cps: Iterable[Interlocking], local: Iterable[LocalSwitch], local_name: str = "switches.csv"
) -> dict[str, MainUpperSwitch]:
    """Switch number -> MainUpperSwitch, from the main and upper interlockings (their control points) and the local
    switches. Stops on a lower level interlocking among `cps` or a switch in both."""
    cps = list(cps)
    lower_level = [cp.name for cp in cps if cp.level not in LEVEL_NUMBERS]
    if lower_level:
        raise FactsError(f"join_main_upper: {', '.join(lower_level)} are not main or upper interlockings")
    out = {s: MainUpperSwitch(s, cp.level, cp.area, cp.name) for cp in cps for s in cp.switches}
    for r in local:
        if r.switch in out:
            raise FactsError(
                f"switch {r.switch} is in a control point and in {local_name} (line {r.line}, {out[r.switch].cp})"
            )
        out[r.switch] = MainUpperSwitch(r.switch, r.level, r.area, notes=r.notes, wired=r.wired)
    return out
