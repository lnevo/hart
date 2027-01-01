"""switches.csv's rows: the record, the read and its checks (wiki/pipelines/switch-facts.md)."""

from __future__ import annotations

import csv
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from . import permanent_numbers
from ..core.errors import FactsError
from ..core.files import open_text
from .device_files import ONE_FILE, master_path
from .fact_rows import _int, _where, read_rows
from .levels import ALL_LEVELS, LOWER, MAIN_UPPER, Level, parse_level

HANDS = {"", "L", "R"}
SWITCH_COLUMNS = (
    "level",
    "switch",
    "half",
    "os_id",
    "closed_id",
    "thrown_id",
    "hand",
    "hand_source",
    "area",
    "le_ident",
    "cats_inverted",
    "ctc_is",
    "ctc_signals",
    "notes",
)
# A lower level row's OS block and legs are given by their device IDs only (os_id, closed_id, thrown_id). SwitchRow's
# os_block, closed_leg and thrown_leg are the name store's names of those IDs (devices.user_names), so a rename in
# devices_field.csv reaches every reader; a LABEL_COLUMNS column (a copy of a name) in the header stops the read.
LEG_IDS = {"os_block": "os_id", "closed_leg": "closed_id", "thrown_leg": "thrown_id"}
LABEL_COLUMNS = tuple(LEG_IDS)
HAND_SOURCES = ("plan", "owner")  # plan: build_hands.py writes it from the plan graph; owner: hand-kept
# Columns that hold a fact of the whole switch: given on its first row only (a crossover's later rows leave them blank)
# Read when the header has it (a short row or an older file reads it as blank)
SWITCH_OPTIONAL = ("wired", "continuing_closed")
SWITCH_WIDE = ("area", "le_ident", "cats_inverted", "ctc_is", "ctc_signals", "notes", "wired", "continuing_closed")
# The lower level's bindings to its live Layout Editor, CATS desks and USS CTC board; main and upper leave them blank
LOWER_LEVEL_ONLY = ("le_ident", "cats_inverted", "ctc_is", "ctc_signals", "continuing_closed")
OS_BLOCK = re.compile(r"OS Switch (\d+)([a-z]?)")
HALF_OS_ID = re.compile(r"os:\d+:A-\w+")  # a lower level crossover half's OS block ID (hartlib.layout.device_ids)


@dataclass(frozen=True)
class SwitchRow:
    """A row of switches.csv: one OS block of a lower level switch (keyed by os_block), or one half of a main or upper
    switch (keyed by half, the label the drawings print: 107, or a crossover half 101A). switches.columns.csv says
    what each column holds. os_block, closed_leg and thrown_leg are no columns: on a row keyed by its OS block they
    are the name store's names of os_id, closed_id and thrown_id (read_switch_rows); a row keyed by its half has
    none."""

    line: int
    level: Level
    switch: int
    half: str
    os_block: str
    closed_leg: str
    thrown_leg: str
    hand: str
    hand_source: str
    area: str
    le_ident: str
    cats_inverted: str
    ctc_is: str
    ctc_signals: str
    notes: str
    os_id: str = ""  # the device IDs of the OS block and legs (LEG_IDS): the lower level's key
    closed_id: str = ""
    thrown_id: str = ""
    wired: str = ""  # yes: a local main or upper switch the owner wires with no leg on the main route
    continuing_closed: str = ""

    @property
    def by_os(self) -> bool:
        """Whether the row is keyed by its OS block's device ID (os_id: the lower level's rows today), not by its half:
        its shape follows this column, not its level."""
        return bool(self.os_id)

    @property
    def key(self) -> str:
        return self.os_block if self.by_os else self.half


def switch_names(path: Path) -> Mapping[tuple[str, str], str]:
    """The name store's {(level, id): user name} for switches.csv at `path`: the device master beside it (a pair's
    devices_generated.csv, else a one-file copy's devices.csv: a test's copy), else the repo's
    (hartlib.layout.devices.user_names). FactsError (a DevicesError) on a master that does not load."""
    from . import devices  # devices imports this module, so the import waits for the call

    data = Path(path).parent
    for source in (master_path(data), data / ONE_FILE):
        if source.is_file():
            return devices.user_names(source)
    return devices.user_names()  # a copy of switches.csv alone (a test's) names by this repo's master


def _no_label_columns(path: Path) -> None:
    """FactsError when switches.csv's header has a name column (LABEL_COLUMNS): the name store holds the names."""
    try:
        with open_text(path) as fh:
            header = next(csv.reader(fh), [])
    except OSError:
        return  # read_rows says why it cannot be read
    given = [c.strip() for c in header if c.strip() in LABEL_COLUMNS]
    if given:
        raise FactsError(
            f"{path.name}: {', '.join(given)} are no columns: a row gives the device IDs (os_id, "
            "closed_id, thrown_id) and the name store gives their names"
        )


SwitchNames = Mapping[tuple[str, str], str]


def read_switch_rows(path: Path, names: SwitchNames | Callable[[], SwitchNames] | None = None) -> list[SwitchRow]:
    """switches.csv's rows in file order, each held to the shape of its key, not its level: a row keyed by its OS block
    (an os_id: the lower level's rows today, SwitchRow.by_os) or by its half (main and upper's).
    An OS-keyed row's os_block, closed_leg and thrown_leg are the names of its os_id, closed_id and thrown_id in
    `names` ({(level, id): user name}; switch_names of `path` by default, read when the first such row is met).
    Stops with FactsError naming the file and line on: a missing column, a name column (LABEL_COLUMNS: the file
    holds IDs, not copies of names), a level that is not 1, 2 or 3, a switch number on two levels or on rows that are
    not together, a key (an os_block, or a half) given twice, an os_id that is not os:<n> or os:<n>:<half>, an
    OS-keyed row without its legs' IDs, an ID the name store has no device for, an OS-keyed row with a half or a plan
    hand_source, a half-keyed row with a leg ID, a column of the live bindings (LOWER_LEVEL_ONLY) or a half that is not
    its number (107) or its number and A or B (101A), a half-keyed switch whose rows are not either one half {n} or
    both {n}A and {n}B, a hand that is not L, R or blank, a hand with no hand_source (plan or owner) or an owner
    hand_source with no hand (a plan row's blank hand is build_hands.py's to fill), and a whole-switch column
    (SWITCH_WIDE; on an OS-keyed switch the hand too) on a switch's later row. A half-keyed row has no OS block or
    legs."""
    return read(path, names)


def switch_groups(rows: Iterable[SwitchRow], levels: Iterable[int]) -> dict[int, list[SwitchRow]]:
    """Switch number -> its rows (first row first) of the given levels, in file order."""
    levels = set(levels)
    out: dict[int, list[SwitchRow]] = {}
    for r in rows:
        if r.level in levels:
            out.setdefault(r.switch, []).append(r)
    return out


class _LegNames:
    """The name store read_switch_rows names an OS-keyed row's legs from: `given`, a callable that gives it, or
    switch_names of `path`, each loaded at the first row that needs it (main and upper rows need no master)."""

    def __init__(self, path: Path, given: SwitchNames | Callable[[], SwitchNames] | None) -> None:
        self.path, self.given = path, given
        self.names: SwitchNames | None = None

    def __call__(self) -> SwitchNames:
        if self.names is None:
            given = self.given
            self.names = switch_names(self.path) if given is None else given() if callable(given) else given
        return self.names


class _Row(NamedTuple):
    cells: Mapping[str, str]
    n: int
    level: Level
    line: int
    later: bool
    by_os: bool
    where: str


def _check_together(row: _Row, first_of: Mapping[int, tuple[int, int]], path: Path) -> None:
    """A switch number is on one level, and its rows go together."""
    n, level, line, later, where = row.n, row.level, row.line, row.later, row.where
    if n not in first_of:
        return
    lv, ln = first_of[n]
    if lv != level:
        raise FactsError(
            f"{path.name} lines {ln} (level {lv}) and {line} (level {level}) both use Switch {n}; "
            "switch numbers are unique railroad-wide"
        )
    if not later:
        raise FactsError(f"{where}: Switch {n} is also on line {ln}; a switch's rows go together")


def _leg_labels(row: _Row, names: _LegNames) -> dict[str, str]:
    """An OS-keyed row's os_block, closed_leg and thrown_leg: the name store's names of its device IDs (the name is
    the owner's, a rename in devices_field.csv is allowed: only the ID carries the number). A half-keyed row has no
    OS block or legs, and no leg IDs."""
    r, n, level, where = row.cells, row.n, row.level, row.where
    labels = dict.fromkeys(LEG_IDS, "")
    if not row.by_os:
        if any(r[c] for c in LEG_IDS.values()):
            raise FactsError(
                f"{where}: closed_id and thrown_id go with an os_id (a row keyed by its OS block); a "
                "row keyed by its half leaves them blank"
            )
        return labels
    if not re.fullmatch(rf"os:{n}(:[A-Z0-9-]+)?", r["os_id"]) or not r["closed_id"] or not r["thrown_id"]:
        raise FactsError(
            f"{where}: a row keyed by its OS block gives the device IDs of it (os_id os:{n}, "
            f"or os:{n}:<half>) and of its legs (closed_id, thrown_id), not {r['os_id']!r}, "
            f"{r['closed_id']!r}, {r['thrown_id']!r}"
        )
    store = names()
    for label, ident in LEG_IDS.items():
        name = store.get((str(level), r[ident]))
        if not name:
            raise FactsError(
                f"{where}: {ident} {r[ident]} is no level {level} device of the device master "
                "(a new export dropped it, or the ID is mistyped: give the device's id)"
            )
        labels[label] = name
    return labels


def _check_key_cells(row: _Row) -> None:
    """An OS-keyed row has no half and an owner's hand; a half-keyed row's half is its number (or with A or B) and
    it leaves the live bindings (LOWER_LEVEL_ONLY) blank."""
    r, n, where = row.cells, row.n, row.where
    if row.by_os:
        if r["wired"]:
            raise FactsError(f"{where}: wired is for main and upper switches; every lower level switch is wired")
        if r["half"]:
            raise FactsError(
                f"{where}: a row keyed by its OS block has no half (its os_block is its key), not {r['half']!r}"
            )
        if r["hand_source"] == "plan":
            raise FactsError(
                f"{where}: hand_source plan is for rows keyed by their half (build_hands.py); the "
                "hands of rows keyed by their OS block are the owner's"
            )
        return
    if r["half"] not in (str(n), f"{n}A", f"{n}B"):
        raise FactsError(f"{where}: half is {n}, {n}A or {n}B, not {r['half']!r}")
    if r["wired"] not in ("", "yes"):
        raise FactsError(f"{where}: wired is yes or blank, not {r['wired']!r}")
    if r["wired"] and not r["area"]:
        raise FactsError(
            f"{where}: wired yes is for a local switch (one with an area); a control point switch is wired already"
        )
    given = [c for c in LOWER_LEVEL_ONLY if r[c]]
    if given:
        raise FactsError(
            f"{where}: {', '.join(given)} bind a row keyed by its OS block (the lower level's) to the "
            "live panels; a row keyed by its half leaves them blank"
        )


def _check_hand(row: _Row, first_line: int) -> None:
    """hand is L, R or blank with its hand_source (a plan row may wait for build_hands.py to fill its hand; an owner
    row gives one); a whole-switch column, and an OS-keyed switch's hand (Switch.hand), only on its first row."""
    r, by_os, later, where = row.cells, row.by_os, row.later, row.where
    if r["hand"] not in HANDS:
        raise FactsError(f"{where}: hand is L, R or blank, got {r['hand']!r}")
    if (
        (r["hand"] and not r["hand_source"])
        or (r["hand_source"] and r["hand_source"] not in HAND_SOURCES)
        or (r["hand_source"] == "owner" and not r["hand"])
    ):
        raise FactsError(
            f"{where}: a hand needs a hand_source ({' or '.join(HAND_SOURCES)}), and an owner "
            f"hand_source a hand; got hand {r['hand']!r}, hand_source {r['hand_source']!r}"
        )
    wide = SWITCH_WIDE + (("hand", "hand_source") if by_os else ())
    repeated = [c for c in wide if later and r[c]]
    if repeated:
        raise FactsError(
            f"{where}: {', '.join(repeated)} hold a fact of the whole switch: give them on its first "
            f"row (line {first_line}) only"
        )


def _check_groups(out: Iterable[SwitchRow], path: Path) -> None:
    """A switch's rows are all keyed by their OS block or all by their half; a half-keyed switch has half {n}, or
    halves {n}A and {n}B."""
    for n, rs in switch_groups(out, ALL_LEVELS).items():
        if any(r.by_os for r in rs):
            if not all(r.by_os for r in rs):
                raise FactsError(
                    f"{_where(path, rs[0].line)} (Switch {n}): a switch's rows are all keyed by their OS "
                    "block (os_id) or all by their half"
                )
            continue
        halves = sorted(r.half for r in rs)
        if halves not in ([str(n)], [f"{n}A", f"{n}B"]):
            raise FactsError(
                f"{_where(path, rs[0].line)} (Switch {n}): a switch keyed by its halves has one row, "
                f"half {n}, or two, halves {n}A and {n}B; not {', '.join(halves)}"
            )


def read(path: Path, names: SwitchNames | Callable[[], SwitchNames] | None = None) -> list[SwitchRow]:
    """hartlib.layout.railroad_facts.read_switch_rows, in named steps."""
    _no_label_columns(path)
    leg_names = _LegNames(path, names)
    out: list[SwitchRow] = []
    keys: dict[str, int] = {}
    first_of: dict[int, tuple[int, int]] = {}  # switch -> (level, line of its first row)
    for line, r in permanent_numbers.filled_rows(path, read_rows(path, SWITCH_COLUMNS, optional=SWITCH_OPTIONAL)):
        n = _int(r["switch"], _where(path, line), "switch")
        where = f"{_where(path, line)} (Switch {n})"
        level = parse_level(r["level"], where)
        later = bool(out) and out[-1].switch == n
        by_os = bool(r["os_id"])  # the row's key, not its level, gives its shape
        at = _Row(r, n, level, line, later, by_os, where)
        _check_together(at, first_of, path)
        first_of.setdefault(n, (level, line))
        if by_os != (level == LOWER):
            # only the lower level's switches are bound to the live panels (lower_level_switches, switch_turnouts) so
            # far: a main or upper row is keyed by its half until its switches are bound
            raise FactsError(
                f"{where}: a lower level row is keyed by its OS block and gives the device IDs of it (os_id "
                f"os:{n}, or os:{n}:<half>) and of its legs (closed_id, thrown_id); a main or upper row "
                f"is keyed by its half until its switches are bound; not os_id {r['os_id']!r}"
            )
        labels = _leg_labels(at, leg_names)
        _check_key_cells(at)
        _check_hand(at, first_of[n][1])
        row = SwitchRow(line, level, n, **labels, **{c: r[c] for c in SWITCH_COLUMNS[2:] + SWITCH_OPTIONAL})
        if row.key in keys:
            raise FactsError(f"{path.name} lines {keys[row.key]} and {line}: both are {row.key}")
        keys[row.key] = line
        out.append(row)
    _check_groups(out, path)
    return out


@dataclass(frozen=True)
class LocalSwitch:
    """A main or upper switch in no control point (a switches.csv switch whose first row gives its area): yards and
    spurs. `wired`: the owner wires it though no leg of it is on the main route (switches.csv wired yes)."""

    line: int
    switch: str
    level: int
    area: str
    notes: str = ""
    wired: bool = False


def local_switches(rows: list[SwitchRow]) -> list[LocalSwitch]:
    """The main and upper switches whose first row of switches.csv (read_switch_rows) gives an area, in file order."""
    return [
        LocalSwitch(rs[0].line, str(n), rs[0].level, rs[0].area, rs[0].notes, rs[0].wired == "yes")
        for n, rs in switch_groups(rows, MAIN_UPPER).items()
        if rs[0].area
    ]


def read_local_switches(path: Path) -> list[LocalSwitch]:
    return local_switches(read_switch_rows(path))
