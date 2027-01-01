"""The owner's hand lists in jmri/layouts/hart/data/: each file's one reader, which checks its shape and stops with
HandListError naming the file and line (every read of layout data goes through hartlib).

    from hartlib.layout import hand_lists
    hand_lists.read_block_overrides(path)          # block_overrides.csv: the owner's hand facts about blocks
    hand_lists.read_main_lines("lower")            # main_lines.csv: the main lines of a schematic sheet
    hand_lists.read_mast_cells()                   # mast_cells.csv: the masts on the parked USS CTC board
    hand_lists.read_uss_cells(), read_uss_plants() # uss_board_cells.csv, uss_board_plants.csv: that board's grid
    hand_lists.read_retired_masts()                # retired_virtual_masts.csv: the virtual masts dropped from a level
    hand_lists.read_sheet_rows()                   # sheets.csv: the station detail sheets, as rows
    hand_lists.read_panel_items()                  # panel_items.json: the Layout Editor panel's own items, as loaded
    hand_lists.read_panel_lamps()                  # panel_lamps.csv: the status lamps those items show

- block_overrides.csv (schematic/): read_block_overrides. Every level's rows, keyed by switch numbers, so a new
  export moves a row with its track; a track row's `block` is an OS block's device ID, named here from the plan and
  the name store (os_block_name). The panel builders (jmri/build/schematic: block_override_rows) read it here.
- main_lines.csv (schematic/): read_main_lines. Each stop's tracks are block IDs and come back by the name store's
  names (resolve_stop), so a rename in devices_field.csv changes no row. build_main_route.py reads it here.
- mast_cells.csv, uss_board_cells.csv, uss_board_plants.csv: the parked USS CTC machine's board (its grid frozen
  from the hand-wired CATS desk) and the hand-wired desks' lamp placements. Read by
  jmri/layouts/hart/scripts/layout_facts.py and jmri/build/schematic/check_layout_facts.py.
  mast_cells.csv gives masts by permanent number.
- retired_virtual_masts.csv (schematic/): read_retired_masts, {mast: system name} with each row checked, so a dropped
  mast's ordinal stays taken. jmri/build/schematic/virtual_mast_names.py (read_retired) reads it here.
- sheets.csv (schematic/): read_sheet_rows, the rows with their lines; jmri/build/schematic/build_station_sets.py
  (read_sheets) checks them against the stations.
- panel_items.json (schematic/): read_panel_items, the parsed file; jmri/build/schematic/panel_items.py (load) checks its
  items, for build_layout_le.py.
- panel_lamps.csv (schematic/): read_panel_lamps, one PanelLamp per status lamp, keyed by system name;
  jmri/build/schematic/panel_items.py (status_rows) writes their device master rows and checks an item shows each one.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Literal, NamedTuple, cast, get_args

from . import level_masts, levels
from . import paths

from . import layer_files, lcos_nodes, permanent_numbers
from .railroad_facts import natural, read_rows
from ..core.errors import FactsError, HartlibError
from ..core.files import open_text

DATA = paths.LAYOUT_DATA
SCHEMATIC = DATA / "schematic"


class HandListError(HartlibError, ValueError):
    """A hand list that cannot be read or is not in its shape; the message names the file and line."""


def _dict_rows(path: Path) -> tuple[list[dict[Any, Any]], Sequence[str] | None]:
    try:
        reader = csv.DictReader(open_text(path))
        return list(reader), reader.fieldnames
    except OSError as exc:
        raise HandListError(f"cannot read {Path(path).name}: {exc}") from exc


def _filled_rows(path: Path) -> tuple[list[dict[Any, Any]], Sequence[str] | None]:
    rows, header = _dict_rows(path)
    try:
        return [r for _line, r in permanent_numbers.filled_rows(Path(path), enumerate(rows, 2))], header
    except FactsError as exc:
        raise HandListError(str(exc)) from exc


# ---------------------------------------------------------------- block_overrides.csv

OVERRIDES_NAME = "block_overrides.csv"  # in the schematic data folder, beside plan_overrides.json
TRACK_KEY_COLUMNS = ["switch_a", "switch_b", "parallel"]
# `parallel` has two uses: on a split, track or running row, the track's place among tracks with the same end switches (1 to
# 4, plan order); on a crossover_half row, the half's letter, 1 a or 2 b (HALF_LETTERS). Both say which of two or
# more things sharing switch_a and switch_b the row means.
OVERRIDE_COLUMNS = ["level", "kind"] + TRACK_KEY_COLUMNS + ["end", "block", "cm", "inside", "notes"]
OVERRIDE_KINDS = ("split", "track", "crossover_half", "running")
SWITCH_NUMBER = re.compile(r"\d+")
HALF_LETTERS = "ab"  # a crossover_half row's parallel 1 or 2: the half's letter
PLAN_LETTERS = "AB"  # on main and upper, the same: the plan letter of the half's switch (119A, 119B)
PLAN_LETTER_LEVELS = levels.MAIN_UPPER_TEXTS  # the levels whose crossover halves are keyed by their plan letter
OS_ID = re.compile(r"os:(?P<n>\d+)(?::A-(?P<to>\d+)[A-Z]?[A-D]|:(?P<corner>[A-D]))?")


def key_problem(row: dict) -> str:
    """Why a row's switch_a, switch_b and parallel are not a track key ("" when they are)."""
    a, b, par = row["switch_a"], row["switch_b"], row["parallel"]
    if not SWITCH_NUMBER.fullmatch(a) or (b and not SWITCH_NUMBER.fullmatch(b)):
        return f"switch_a {a!r} and switch_b {b!r} are switch numbers (switch_b blank for a spur)"
    if b and natural(a) > natural(b):
        return f"switch_a {a} and switch_b {b} are in number order, lower first"
    if par and par not in ("1", "2", "3", "4"):
        return f"parallel {par!r} is blank or the track's place in plan order (plan_order), 1 to 4"
    return ""


def read_block_overrides(
    path: Path = SCHEMATIC / OVERRIDES_NAME,
    kinds: tuple[str, ...] = OVERRIDE_KINDS,
    names: Mapping[tuple[str, str], str] | None = None,
) -> list[dict]:
    """The rows of `kinds` of block_overrides.csv (OVERRIDE_COLUMNS), the owner's hand facts about blocks, each with
    its `line` and its `cm` a number (None when blank); a short row's missing trailing fields are empty. Every row of
    every kind is checked for its shape, whichever kinds are asked for, so a bad row stops every reader of the file;
    resolving a row against the drawing is the schematic plugin's (block_overrides; block_override_rows
    .read_overrides gives it the rows). A row of any level (1 lower, 2 main, 3 upper), keyed by switch numbers so a new
    export moves it with its track:
    - split: the track switch_a to switch_b (given lower first; parallel where two tracks run between them,
      the plugin's plan_tracks.find_track) is two blocks parted at its turnback. The OWNER'S CHOICE, not a rule (a rule
      would catch every intermediate loop). No end, block, cm or inside.
    - running: the track (as for split) counts as running track where the plugin's mast rule would not have it so, which
      makes the home masts facing it searchlights. The columns of a split.
    - track: the track switch_a to switch_b (as for split), or with `end` one of them the piece of it at that end, is
      part of `block`, an OS block by its device ID (os:15, a crossover half's os:35:A-39A),
      where the field wiring (or, on main and upper, the owner) says so; `cm` the piece's length, for a piece at one
      end whose track keeps the rest; `inside` yes keeps it inside its OS block with no JMRI or layout block of its
      own. The plugin's block_layer has the rules. The row comes back with `block` the OS block's generated name
      (os_block_name; `names` as there) and `id` the ID, so an owner's rename of the OS block (devices_field.csv)
      changes no row here.
    - crossover_half: `block` the half's own OS block by its device ID, os:<n>:A-<end> (the half whose leg A runs to
      that end: os:7:A-13C), switch_a its crossover's number n and switch_b the end's switch, as the ID has them;
      `parallel` 1 or 2, the half's letter a or b (HALF_LETTERS). The letter is the owner's: the desks label the half
      by it (7A, 7B) and the generator names the half OS Switch <n><letter>, so the owner's name for it
      (devices_field.csv, by its ID) is free and nothing reads a letter off a name. The row comes back with `id` the
      ID, `half` the letter and `block` the generated name, as a track row does. No end, cm or inside; each letter
      once per crossover. On main and upper (levels 2 and 3, PLAN_LETTER_LEVELS) the plan labels each half's switch
      with its letter (119A, 119B), and a half's leg A may run to a buffer stop (243B), so a row there is keyed by
      that letter: switch_a the crossover, switch_b empty, `parallel` 1 or 2 (A or B) and `block` os:<n>:<letter>
      (os:119:A), named OS Switch <n>a or <n>b the same way. Every crossover has at least two
      blocks, one per half (a double crossover four, one per corner).
    HandListError naming the file and line on columns not OVERRIDE_COLUMNS, a level not 1 to 3, a kind not
    OVERRIDE_KINDS, or a row not in its kind's shape."""
    unknown = sorted(set(kinds) - set(OVERRIDE_KINDS))
    if unknown:
        raise HandListError(f"{path.name}: no kind {', '.join(unknown)} (kinds: {', '.join(OVERRIDE_KINDS)})")
    rows, header = _filled_rows(path)
    if header != OVERRIDE_COLUMNS:
        raise HandListError(f"{path.name}: columns {header}, not {OVERRIDE_COLUMNS}")
    out: list[dict[str, Any]] = []
    bad: list[str] = []
    halves = _Halves()
    for i, raw in enumerate(rows, 2):
        try:
            r = _override_row(raw, i)
        except HandListError as exc:
            bad.append(str(exc))
            continue
        if r["kind"] == "crossover_half":  # every half, whichever kinds are asked for: a track row's OS block
            bad += halves.add(r)
        if r["kind"] in kinds:
            out.append(r)
    if not bad:
        bad = _name_track_rows(out, halves.names, names)
    if bad:
        raise HandListError(f"{path.name}: " + "; ".join(bad))
    return out


def _override_row(raw: Mapping[Any, Any], line: int) -> dict[str, Any]:
    if None in raw:  # a short row's missing trailing fields are empty, as csv reads them
        raise HandListError(f"line {line}: more fields than the header's {len(OVERRIDE_COLUMNS)}")
    r: dict[str, Any] = {k: (v or "").strip() for k, v in raw.items()}
    r["line"] = line
    if r["kind"] != "crossover_half" and r["switch_b"]:
        r["switch_a"], r["switch_b"] = sorted((r["switch_a"], r["switch_b"]), key=natural)
    problem = override_problem(r)
    if problem:
        raise HandListError(f"line {line} (level {r['level']}, kind {r['kind']}): {problem}")
    r["cm"] = float(r["cm"]) if r["cm"] else None
    return r


class _Halves:
    def __init__(self) -> None:
        self.names: dict[tuple[str, str, str], str] = {}  # (level, switch, switch_b) -> the half's OS block
        self.lines: dict[tuple[str, str, str], int] = {}  # (level, switch, half letter) -> its line

    def add(self, r: dict[str, Any]) -> list[str]:
        r["id"], r["half"] = r["block"], HALF_LETTERS[int(r["parallel"]) - 1]
        r["block"] = f"OS Switch {r['switch_a']}{r['half']}"
        line = r["line"]
        other = self.lines.setdefault((r["level"], r["switch_a"], r["half"]), line)
        self.names[(r["level"], r["switch_a"], r["switch_b"])] = r["block"]
        if other != line:
            return [f"line {line}: Switch {r['switch_a']}'s half {r['half']} is given on line {other} too"]
        return []


def _name_track_rows(
    rows: list[dict[str, Any]], halves: Mapping[tuple[str, str, str], str], names: Mapping[tuple[str, str], str] | None
) -> list[str]:
    bad = []
    for r in rows:
        if r["kind"] == "track":
            r["id"] = r["block"]
            try:
                r["block"] = os_block_name(r["level"], r["id"], halves, names)
            except HandListError as exc:
                bad.append(f"line {r['line']}: {exc}")
    return bad


def half_letters(path: Path = SCHEMATIC / OVERRIDES_NAME) -> dict[tuple[str, str], str]:
    """{(level, a crossover half's OS block ID): its letter a or b}, from block_overrides.csv's crossover_half rows
    (the owner's letters: a desk labels the half 7A, 7B by them, never by its name). HandListError as
    read_block_overrides."""
    return {(r["level"], r["id"]): r["half"] for r in read_block_overrides(path, ("crossover_half",))}


def os_block_name(
    level: str,
    ident: str,
    halves: Mapping[tuple[str, str, str], str],
    names: Mapping[tuple[str, str], str] | None = None,
) -> str:
    """The generated name of the OS block with device ID `ident`: os:<n> is OS Switch <n>; a crossover half,
    os:<n>:A-<end>, is the half whose leg A runs to the end's switch, named by its crossover_half row (`halves`:
    {(level, crossover, switch): name}); a double crossover's corner, os:<n>:<leg>, is named by the device
    master (`names`, hartlib.layout.devices.user_names, default the repo's: its letter is not its leg). HandListError on an ID of no OS block, a half with no crossover_half row, or a corner the master
    lacks."""
    m = OS_ID.fullmatch(ident)
    if not m:
        raise HandListError(
            f"block {ident!r} is no OS block ID (os:<switch>, a crossover half's os:<switch>:A-<end>, "
            "or a double crossover corner's os:<switch>:<leg>)"
        )
    if m.group("corner"):
        if names is None:
            from . import devices

            names = devices.user_names()
        name = names.get((level, ident))
        if name is None:
            raise HandListError(f"block {ident}: no level {level} OS block of the device master has this id")
        return name
    if not m.group("to"):
        return f"OS Switch {m.group('n')}"
    name = halves.get((level, m.group("n"), m.group("to")))
    if name is None:
        raise HandListError(
            f"block {ident}: no crossover_half row of Switch {m.group('n')} whose leg A runs to Switch {m.group('to')}"
        )
    return name


def override_problem(r: dict) -> str:
    """Why a block_overrides.csv row (its fields stripped) is not in its kind's shape ("" when it is)."""
    if r["level"] not in levels.ALL_TEXTS or r["kind"] not in OVERRIDE_KINDS:
        return f"level is {levels.either()} and kind one of {', '.join(OVERRIDE_KINDS)}"
    if r["kind"] in ("split", "running"):
        return _whole_track_problem(r)
    if r["kind"] == "track":
        return _track_problem(r)
    return _plan_half_problem(r) if r["level"] in PLAN_LETTER_LEVELS else _half_problem(r)


def _whole_track_problem(r: dict) -> str:
    if r["end"] or r["block"] or r["cm"] or r["inside"]:
        return f"a {r['kind']} row is a track's switch_a, switch_b and parallel, with no end, block, cm or inside"
    return key_problem(r)


def _plan_half_problem(r: dict) -> str:
    m = OS_ID.fullmatch(r["block"])
    letter = PLAN_LETTERS[int(r["parallel"]) - 1] if r["parallel"] in ("1", "2") else ""
    if (
        not (m and m.group("corner") and m.group("n") == r["switch_a"] and m.group("corner") == letter)
        or r["switch_b"]
        or r["end"]
        or r["cm"]
        or r["inside"]
    ):
        return (
            "a main or upper crossover half is switch_a (the crossover), no switch_b, parallel 1 or 2 (its "
            "plan letter A or B, 119A, 119B) and block os:<switch>:<that letter>, with no end, cm or inside"
        )
    return ""


def _half_problem(r: dict) -> str:
    m = OS_ID.fullmatch(r["block"])
    if not (m and m.group("to")):
        return (
            f"block {r['block']!r} is no crossover half's OS block ID (os:<switch>:A-<end>, the half whose "
            "leg A runs to that end)"
        )
    if (
        (m.group("n"), m.group("to")) != (r["switch_a"], r["switch_b"])
        or r["parallel"] not in ("1", "2")
        or r["end"]
        or r["cm"]
        or r["inside"]
    ):
        return (
            "a crossover half is switch_a (the crossover) and switch_b (where its leg A track runs), as its "
            "block ID has them, and parallel 1 or 2 (its letter a or b), with no end, cm or inside"
        )
    return ""


def _track_problem(r: dict) -> str:
    if not OS_ID.fullmatch(r["block"]):
        return (
            f"block {r['block']!r} is no OS block ID (a piece of track is part of a switch's OS block: os:<switch>, "
            "a crossover half's os:<switch>:A-<end>, or a double crossover corner's os:<switch>:<leg>)"
        )
    try:
        cm = float(r["cm"]) if r["cm"] else None
    except ValueError:
        cm = -1.0
    if cm is not None and not cm > 0:
        return f"cm {r['cm']!r} is a length in cm, more than 0"
    if r["inside"] not in ("", "yes"):
        return f"inside is yes or empty, not {r['inside']!r}"
    problem = key_problem(r)
    if problem or not r["switch_b"] or (r["end"] and r["end"] not in (r["switch_a"], r["switch_b"])):
        return problem or "a track between two switches, its end empty or one of them"
    return ""


# ---------------------------------------------------------------- main_lines.csv

MAIN_LINES_NAME = "main_lines.csv"
MAIN_LINES = SCHEMATIC / MAIN_LINES_NAME
MAIN_LINE_COLUMNS = ["sheet", "line", "from", "via", "to", "loop", "double", "count", "notes"]
STOP_CELLS = ("from", "via", "to", "loop")
TRACK_PREFIX = "Track "


def split(cell: str) -> list[str]:
    """The items of a `;` list cell, each stripped, empty ones left out."""
    return [p.strip() for p in cell.split(";") if p.strip()]


def resolve_stop(token: str, names: Mapping[tuple[str, str], str] | None, where: str) -> str:
    """A stop as main_lines.csv gives it, with each track in it by its block id, as the plan
    graph names it: the track's name in the name store (`names`, hartlib.layout.devices.user_names) less "Track ", so
    "35@block:33A-35A" is "35@East Lead" and "block:39B-helix" "Helix Outer". A switch number is itself. The ids are
    looked up on every level (a helix track's is the lower level's: its main or upper end carries the same name), so a
    rename in devices_field.csv reaches the route with no row here changed. HandListError on a track given by name, or
    an id the device master does not have."""
    label, at, track = token.rpartition("@") if "@" in token else ("", "", token)
    if not track.startswith("block:"):
        if at or " " in token:
            raise HandListError(
                f"{where}: stop {token!r} names a track by its name; give its block id "
                "(devices_generated.csv's id column, as 35@block:33A-35A or block:39B-helix)"
            )
        return token
    if names is None:
        from . import devices

        names = devices.user_names()
    hit = next((names[(lv, track)] for lv in levels.ALL_TEXTS if (lv, track) in names), None)
    if hit is None:
        raise HandListError(
            f"{where}: stop {token!r}: {track} is no block of the device master (a new export "
            "dropped it: give the track's new id)"
        )
    return f"{label}{at}{hit.removeprefix(TRACK_PREFIX)}"


def is_via_track(item: str) -> bool:
    """Whether an item of `via` is the track the line takes between its stops (block:101A-105B), not a stop."""
    return item.startswith("block:")


def read_main_lines(
    sheet: str, path: Path = MAIN_LINES, names: Mapping[tuple[str, str], str] | None = None
) -> list[dict]:
    """The main lines of one sheet of main_lines.csv (MAIN_LINE_COLUMNS; build_main_route.py's module text says what
    each column holds). The whole file is checked first: its columns, a known sheet on every row, a line name used
    once per sheet, from and to given, count yes or blank, loop and double only on main_upper (lower_level_text reads
    neither); the sheet asked for must have a line. Each stop's tracks are given by block id and come back by name
    (resolve_stop; `names` the name store's, default hartlib.layout.devices.user_names of the repo), a `via` track
    (is_via_track) as it is written. HandListError naming the file and line otherwise."""
    sheets = layer_files.sheets("plan_overrides")
    if sheet not in sheets:
        raise HandListError(f"unknown sheet {sheet!r}: the sheets are {', '.join(sheets)}")
    rows, header = _filled_rows(path)
    if header != MAIN_LINE_COLUMNS:
        raise HandListError(f"{path.name}: expected the columns {', '.join(MAIN_LINE_COLUMNS)}, got {header}")
    seen: set[tuple[str, str]] = set()
    for n, r in enumerate(rows, 2):
        _check_main_line(r, f"{path.name} line {n}", seen, sheets)
    mine = [r for r in rows if r["sheet"] == sheet]
    if not mine:
        raise HandListError(f"{path.name} has no main line on sheet {sheet}")
    if names is None and any("block:" in r[c] for r in mine for c in STOP_CELLS):
        from . import devices

        names = devices.user_names()
    for n, r in enumerate(rows, 2):
        if r["sheet"] != sheet:
            continue
        for c in STOP_CELLS:
            where = f"{path.name} line {n} ({r['line']}), {c}"
            r[c] = (
                ";".join(t if c == "via" and is_via_track(t) else resolve_stop(t, names, where) for t in split(r[c]))
                if c in ("via", "loop")
                else resolve_stop(r[c].strip(), names, where)
            )
    return mine


def _check_main_line(r: dict[Any, Any], where: str, seen: set[tuple[str, str]], sheets: Sequence[str]) -> None:
    if None in r.values() or None in r:
        raise HandListError(f"{where}: expected {len(MAIN_LINE_COLUMNS)} cells ({', '.join(MAIN_LINE_COLUMNS)})")
    r["sheet"] = r["sheet"].strip()
    if r["sheet"] not in sheets:
        raise HandListError(f"{where}: sheet {r['sheet']!r} is not one of {', '.join(sheets)}")
    if not r["line"].strip() or (r["sheet"], r["line"]) in seen:
        raise HandListError(f"{where}: line name {r['line']!r} is empty or repeated on sheet {r['sheet']}")
    seen.add((r["sheet"], r["line"]))
    where = f"{where} ({r['line']})"
    if not r["from"].strip() or not r["to"].strip():
        raise HandListError(f"{where}: from and to are both needed")
    if r["count"].strip() not in ("", "yes"):
        raise HandListError(f"{where}: count is yes or blank, not {r['count']!r}")
    if r["sheet"] == "lower" and (r["loop"].strip() or r["double"].strip()):
        raise HandListError(
            f"{where}: loop and double are only read on the main_upper sheet; a lower level line names its junctions "
            "in via"
        )


# ---------------------------------------------------------------- retired_virtual_masts.csv

RETIRED_MASTS = SCHEMATIC / "retired_virtual_masts.csv"
RETIRED_MAST_COLUMNS = ["mast", "system_name", "dropped", "notes"]


def read_retired_masts(path: Path = RETIRED_MASTS) -> dict[str, str]:
    """{mast: system name} of the virtual masts dropped from any level (RETIRED_MAST_COLUMNS), so their ordinals stay
    taken. Stops on other columns, or a row whose mast is empty or listed twice, whose system name is no
    VirtualSignalMast's (level_masts.virtual_ordinal), or whose ordinal another row has."""
    rows, header = _dict_rows(path)
    if header != RETIRED_MAST_COLUMNS:
        raise HandListError(f"{path.name}: columns {header}, not {RETIRED_MAST_COLUMNS}")
    out, seen = {}, set()
    for n, r in enumerate(rows, 2):
        m, sysname = (r["mast"] or "").strip(), (r["system_name"] or "").strip()
        k = level_masts.virtual_ordinal(sysname)
        if not m or m in out or k is None or k in seen:
            raise HandListError(
                f"{path.name} line {n}: {m!r} {sysname!r} is empty, listed twice, not a virtual "
                "mast's system name, or reuses an ordinal"
            )
        out[m] = sysname
        seen.add(k)
    return out


MAST_NODES = SCHEMATIC / "mast_nodes.csv"
MAST_NODE_COLUMNS = ("level", "id", "node", "supply")
MAST_LEVELS = levels.MAIN_UPPER_TEXTS
TWELVE = "12V"


class MastNode(NamedTuple):
    level: int
    node: int
    twelve: bool
    notes: str = ""
    node_id: str = ""


def _node_address(nodes: Mapping[str, int], node_id: str, where: str) -> int:
    try:
        return lcos_nodes.address_of(nodes, node_id, where)
    except FactsError as exc:
        raise HandListError(str(exc)) from exc


def _node_rows(path: Path, columns: tuple[str, ...], layer: str) -> Iterator[tuple[str, dict[str, str]]]:
    """(where, row) of a main and upper list of nodes, each row with the `id` its device has now."""
    numbers = permanent_numbers.read(permanent_numbers.beside(path.parent.parent))
    for line, r in read_rows(path, columns, optional=("number", "notes")):
        where = f"{path.name} line {line}"
        if r["level"] not in MAST_LEVELS:
            raise HandListError(f"{where}: level {r['level']!r} is not main or upper ({', '.join(MAST_LEVELS)})")
        row = {"id": f"switch:{r.get('switch')}", **r}
        yield where, {**row, "id": permanent_numbers.id_now(row, numbers, layer, "", where)}


def read_mast_nodes(path: Path = MAST_NODES, nodes: Mapping[str, int] | None = None) -> dict[str, MastNode]:
    out: dict[str, MastNode] = {}
    nodes = lcos_nodes.addresses_in(Path(path).parent) if nodes is None else nodes
    for where, r in _node_rows(Path(path), MAST_NODE_COLUMNS, "mast"):
        if not r["id"].startswith("mast:") or r["id"] in out:
            raise HandListError(f"{where}: {r['id']!r} is no mast ID, or is listed twice")
        address = _node_address(nodes, r["node"], where)
        if r["supply"] not in ("", TWELVE):
            raise HandListError(f"{where}: supply {r['supply']!r} is neither empty nor {TWELVE}")
        out[r["id"]] = MastNode(int(r["level"]), address, r["supply"] == TWELVE, r.get("notes") or "", r["node"])
    return out


SWITCH_NODES = SCHEMATIC / "switch_nodes.csv"
SWITCH_NODE_COLUMNS = ("level", "switch", "node")


class SwitchNode(NamedTuple):
    level: int
    node: int
    notes: str = ""
    node_id: str = ""


def read_switch_nodes(path: Path = SWITCH_NODES, nodes: Mapping[str, int] | None = None) -> dict[str, SwitchNode]:
    out: dict[str, SwitchNode] = {}
    nodes = lcos_nodes.addresses_in(Path(path).parent) if nodes is None else nodes
    for where, r in _node_rows(Path(path), SWITCH_NODE_COLUMNS, "turnout"):
        switch = r["id"].removeprefix("switch:")
        if not switch or switch in out:
            raise HandListError(f"{where}: switch {switch!r} is empty, or is listed twice")
        address = _node_address(nodes, r["node"], where)
        out[switch] = SwitchNode(int(r["level"]), address, r.get("notes") or "", r["node"])
    return out


# ---------------------------------------------------------------- sheets.csv

SHEETS_FILE = SCHEMATIC / "sheets.csv"
SHEET_COLUMNS = ("sheet_id", "level", "sheet", "stations")  # and notes, optional


def read_sheet_rows(path: Path = SHEETS_FILE) -> list[tuple[int, dict[str, str]]]:
    """(line, row) of each station detail sheet (SHEET_COLUMNS and notes, values stripped; railroad_facts.read_rows):
    its sheet_id (sheet:<name in lower-case words joined by ->), level, name and its stations as station_ids of
    stations.csv, ';' between them. Stops (FactsError) on a missing column or a row of the wrong length; what the
    cells may hold is the reader's (build_station_sets.read_sheets)."""
    return read_rows(path, SHEET_COLUMNS, optional=("notes",))


# ---------------------------------------------------------------- panel_items.json

PANEL_ITEMS = SCHEMATIC / "panel_items.json"


def read_panel_items(path: Path = PANEL_ITEMS) -> Any:  # the JSON as json.loads gives it
    """The Layout Editor panel's own items file, parsed; HandListError when it cannot be read or parsed. Its shape is
    checked by jmri/build/schematic/panel_items.py (load)."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HandListError(f"cannot read {Path(path).name}: {exc}") from exc


# ---------------------------------------------------------------- panel_lamps.csv

PANEL_LAMPS = SCHEMATIC / "panel_lamps.csv"
PANEL_LAMP_COLUMNS = ["system_name", "layer", "user_name", "assignment", "icon", "jmri_comment", "description"]
LampLayer = Literal["sensor", "head"]
LampAssignment = Literal["field", "virtual"]
LampIcon = Literal["sensor", "signalhead"]
LAMP_ICONS: dict[LampLayer, LampIcon] = {"sensor": "sensor", "head": "signalhead"}  # a layer's icon attribute
LAMP_ASSIGNMENTS: tuple[LampAssignment, ...] = get_args(LampAssignment)


class PanelLamp(NamedTuple):
    """One status lamp of the Layout Editor panel: a row of panel_lamps.csv."""

    system_name: str
    layer: LampLayer
    user_name: str
    assignment: LampAssignment
    icon: LampIcon  # the icon attribute that names it in panel_items.json
    jmri_comment: str
    description: str


def read_panel_lamps(path: Path = PANEL_LAMPS) -> list[PanelLamp]:
    """The panel's status lamps in file order (PANEL_LAMP_COLUMNS, values stripped). HandListError naming the file
    and line on other columns, a row of the wrong length, an empty cell, a layer other than sensor or head, an icon
    that is not its layer's (LAMP_ICONS), an assignment other than field or virtual, a system name or user name
    listed twice, or a file with no rows."""
    name = Path(path).name
    rows, header = _dict_rows(path)
    if header != PANEL_LAMP_COLUMNS:
        raise HandListError(f"{name}: columns {header}, not {PANEL_LAMP_COLUMNS}")
    out: list[PanelLamp] = []
    seen: dict[str, set[str]] = {"system_name": set(), "user_name": set()}
    for n, r in enumerate(rows, 2):
        if None in r or None in r.values():
            raise HandListError(f"{name} line {n}: not {len(PANEL_LAMP_COLUMNS)} fields, as the header has")
        cells = {c: r[c].strip() for c in PANEL_LAMP_COLUMNS}
        empty = [c for c, v in cells.items() if not v]
        if empty:
            raise HandListError(f"{name} line {n}: {', '.join(empty)} empty")
        lamp = _lamp(cells, f"{name} line {n}")
        for col, names in seen.items():
            if cells[col] in names:
                raise HandListError(f"{name} line {n}: {col} {cells[col]!r} is listed twice")
            names.add(cells[col])
        out.append(lamp)
    if not out:
        raise HandListError(f"{name}: no lamps")
    return out


def _lamp(cells: Mapping[str, str], where: str) -> PanelLamp:
    layer, icon, assignment = cells["layer"], cells["icon"], cells["assignment"]
    if layer not in LAMP_ICONS:
        raise HandListError(f"{where}: layer {layer!r} is not one of {', '.join(LAMP_ICONS)}")
    lamp_layer = cast(LampLayer, layer)
    if icon != LAMP_ICONS[lamp_layer]:
        raise HandListError(f"{where}: icon {icon!r}; a {layer} lamp's is {LAMP_ICONS[lamp_layer]}")
    if assignment not in LAMP_ASSIGNMENTS:
        raise HandListError(f"{where}: assignment {assignment!r} is not one of {', '.join(LAMP_ASSIGNMENTS)}")
    return PanelLamp(
        cells["system_name"],
        lamp_layer,
        cells["user_name"],
        cast(LampAssignment, assignment),
        LAMP_ICONS[lamp_layer],
        cells["jmri_comment"],
        cells["description"],
    )


# ---------------------------------------------------------------- the USS CTC board (parked)

MAST_CELLS = "mast_cells.csv"
MAST_CELL_COLUMNS = [
    "mast",
    "x",
    "y",
    "edge",
    "uss_facing",
    "uss_kind",
    "uss_head",
    "sig_location",
    "sig_orient",
    "notes",
]
USS_CELLS = "uss_board_cells.csv"
USS_PLANTS = "uss_board_plants.csv"
EDGES = {"LEFT", "RIGHT", "TOP", "BOTTOM"}
USS_TRACKS = {"HORIZONTAL", "VERTICAL", "UPPERSLASH", "LOWERSLASH", "UPPERBACKSLASH", "LOWERBACKSLASH"}


@dataclass(frozen=True)
class MastCell:
    """A mast's icon on the USS CTC board, and its lamp on the hand-wired CATS desks (whose grid the board keeps)."""

    mast: str
    x: int  # the cell on the USS board's grid (uss_board_cells.csv)
    y: int
    edge: str  # hand-wired desks only: SEC_EDGE of the cell that holds the SECSIGNAL
    uss_facing: str  # E or W on the USS board
    uss_kind: str  # h2: mast icon (two heads); d1: head icon on the only head
    uss_head: str  # that head for d1, blank for h2
    sig_location: str = ""  # hand-wired desks only: PANELSIGNAL SIGLOCATION / SIGORIENT to set, blank to keep
    sig_orient: str = ""


def read_mast_cells(data: Path = DATA) -> list[MastCell]:
    """mast_cells.csv in `data`, in file order (the order the USS board draws the icons). HandListError on a mast or
    a cell and edge given twice, an edge not EDGES, uss_facing not E or W, uss_kind not h2 or d1, a d1 icon without
    its head or an h2 with one, sig_location without sig_orient, columns not MAST_CELL_COLUMNS, a row of another
    number of fields, or an x or y that is not a whole number."""
    out: list[MastCell] = []
    seen: dict[str, int] = {}
    cells: dict[tuple[int, int, str], int] = {}
    with open_text(data / MAST_CELLS) as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != MAST_CELL_COLUMNS:
            raise HandListError(
                f"{MAST_CELLS}: columns {','.join(MAST_CELL_COLUMNS)}, not {','.join(reader.fieldnames or [])}"
            )
        rows = []
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                have = sum(v is not None for k, v in row.items() if k is not None) + len(row.get(None) or [])
                raise HandListError(f"{MAST_CELLS} line {reader.line_num}: {len(MAST_CELL_COLUMNS)} fields, not {have}")
            rows.append({k: v.strip() for k, v in row.items()})
    for line, row in _named_masts(data / MAST_CELLS, rows):
        where = f"{MAST_CELLS} line {line} ({row['mast']})"
        cell = _mast_cell(row, where)
        key = (cell.x, cell.y, cell.edge)
        if cell.mast in seen:
            raise HandListError(f"{MAST_CELLS} lines {seen[cell.mast]} and {line}: same mast {cell.mast}")
        seen[cell.mast] = line
        if key in cells:
            raise HandListError(f"{MAST_CELLS} lines {cells[key]} and {line}: same cell and edge {key}")
        cells[key] = line
        _check_mast_cell(cell, where)
        out.append(cell)
    return out


def _named_masts(path: Path, rows: Sequence[dict[str, str]]) -> Iterator[tuple[int, dict[str, str]]]:
    from . import devices

    names = devices.user_names()
    for line, row in permanent_numbers.filled_rows(path, enumerate(rows, 2)):
        yield line, {**row, "mast": names.get(("1", row["mast"]), row["mast"])}


def _mast_cell(row: Mapping[str, str], where: str) -> MastCell:
    try:
        x, y = int(row["x"]), int(row["y"])
    except ValueError as exc:
        raise HandListError(f"{where}: x and y are whole numbers, not {row['x']!r} and {row['y']!r}") from exc
    return MastCell(
        row["mast"],
        x,
        y,
        row["edge"],
        row["uss_facing"],
        row["uss_kind"],
        row["uss_head"],
        row["sig_location"],
        row["sig_orient"],
    )


def _check_mast_cell(cell: MastCell, where: str) -> None:
    if cell.edge not in EDGES or cell.uss_facing not in ("E", "W") or cell.uss_kind not in ("h2", "d1"):
        raise HandListError(f"{where}: edge {EDGES}, uss_facing E/W, uss_kind h2/d1")
    if (cell.uss_kind == "d1") != bool(cell.uss_head):
        raise HandListError(f"{where}: uss_head is the head for d1 and blank for h2")
    if bool(cell.sig_location) != bool(cell.sig_orient):
        raise HandListError(f"{where}: sig_location and sig_orient go together")


def _noted_rows(path: Path, columns: list[str]) -> list[tuple[int, dict[str, str]]]:
    """(line, row) of a CSV below its `# ` note line, values kept as written (a cell name may hold runs of
    spaces)."""
    with open_text(path) as fh:
        if not fh.readline().startswith("# "):
            raise HandListError(f"{path.name} line 1: the note line (# ...) saying where the file came from")
        reader = csv.DictReader(fh)
        if reader.fieldnames != columns:
            raise HandListError(f"{path.name}: columns {','.join(columns)}, not {','.join(reader.fieldnames or [])}")
        out = []
        for row in reader:
            line = reader.line_num + 1  # + the note line, which the reader did not see
            if None in row or any(v is None for v in row.values()):
                have = sum(v is not None for k, v in row.items() if k is not None) + len(row.get(None) or [])
                raise HandListError(f"{path.name} line {line}: {len(columns)} fields ({','.join(columns)}), not {have}")
            out.append((line, row))
        return out


def read_uss_cells(data: Path = DATA) -> dict[tuple[int, int], dict]:
    """The USS CTC board's grid (uss_board_cells.csv in `data`), frozen from the hand-wired CATS desk,
    in file order: (x, y) -> {tracks: [CATS track kinds], name: the cell's label or None, blocks: [(edge, block or
    None, occupancy sensor or None)]}, the shape the archived gen_ctc_track_plan.build_block read."""
    out: dict[tuple[int, int], dict] = {}
    for line, row in _noted_rows(data / USS_CELLS, ["x", "y", "tracks", "name", "blocks"]):
        where = f"{USS_CELLS} line {line}"
        try:
            xy = (int(row["x"]), int(row["y"]))
        except (TypeError, ValueError) as exc:
            raise HandListError(f"{where}: x and y are whole numbers") from exc
        if xy in out:
            raise HandListError(f"{where}: cell {xy} is listed twice")
        tracks = [t for t in row["tracks"].split(";") if t]
        if set(tracks) - USS_TRACKS:
            raise HandListError(f"{where}: tracks are {', '.join(sorted(USS_TRACKS))}, not {row['tracks']!r}")
        blocks = []
        for item in [b for b in row["blocks"].split(";") if b]:
            parts = item.split("|")
            if len(parts) != 3 or parts[0] not in EDGES or not (parts[1] or parts[2]):
                raise HandListError(f"{where}: a block is EDGE|block|sensor (block or sensor given), not {item!r}")
            blocks.append((parts[0], parts[1] or None, parts[2] or None))
        out[xy] = dict(tracks=tracks, name=row["name"] or None, blocks=blocks)
    return out


def read_uss_plants(data: Path = DATA) -> dict[tuple[int, int], str]:
    """(x, y) -> OS block of each switch plant on the USS CTC board grid (uss_board_plants.csv in `data`), in its
    drawing order. Each cell holds track in uss_board_cells.csv; the hand-wired CATS desks put their plants there
    too."""
    cells = read_uss_cells(data)
    out: dict[tuple[int, int], str] = {}
    seen: dict[str, int] = {}
    for line, row in _noted_rows(data / USS_PLANTS, ["os_block", "x", "y", "notes"]):
        where = f"{USS_PLANTS} line {line} ({row['os_block']})"
        try:
            xy = (int(row["x"]), int(row["y"]))
        except (TypeError, ValueError) as exc:
            raise HandListError(f"{where}: x and y are whole numbers") from exc
        if not row["os_block"] or row["os_block"] in seen or xy in out:
            raise HandListError(f"{where}: an OS block or cell that is empty or given twice")
        if not cells.get(xy, {}).get("tracks"):
            raise HandListError(f"{where}: {USS_CELLS} has no track in cell {xy}")
        seen[row["os_block"]] = line
        out[xy] = row["os_block"]
    return out
