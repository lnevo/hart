"""Every level's device-map rows in the device master's form: the owner's values over the generated ones, each
block's bean names, the turnouts that start Thrown, and the checks that hold the rows to the drawing and to the
virtual name grammar. build_device_map.master_outputs passes the lower level's rows (device_map_as_built) through these
too and writes the master.
"""

from __future__ import annotations

import functools
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import le_common  # noqa: E402  band_levels, LOWER_LEVELS
from device_map_inputs import LOWER_LEVEL  # noqa: E402
from device_map_records import DeviceMapRow, MasterCells, cells  # noqa: E402
from device_map_rows import WRITER, follow_swaps, owner_over  # noqa: E402
from device_map_schematic import builder  # noqa: E402
from hartlib.layout import block_numbering, railroad  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from hartlib.layout.device_rows import DeviceRow  # noqa: E402
from mast_plan import Bands  # noqa: E402  the plugin's solved bands
from map_error import MapError  # noqa: E402

natural = railroad.natural


class Beans(NamedTuple):
    """The two bean names of a block this script numbers (a part, or a block the owner names no beans for)."""

    jmri_name: str  # IB:AUTO:<nnnn>
    layout_block: str  # ILB<n>


class NameMemory(NamedTuple):
    """What part_bean_names keeps its numbers by (lower_level_part_names): {device ID: the beans block_numbering.csv
    gives it}, and every bean name taken elsewhere."""

    mine: dict[str, Beans]
    taken: set[str]


# a new lower level part's number: the first above the lower level's last JMRI block (IB:AUTO:0051)
PART_BLOCK_FIRST = 52
BEAN_NAME = re.compile(r"\bIB:AUTO:\d{4}\b|\bILB\d+\b")


def master_rows(rows: Iterable[DeviceMapRow]) -> list[MasterCells]:
    """`rows` (the device-map form) as master rows written by the builder (hartlib.layout.devices.master_row)."""
    return [devices.master_row(cells(o), WRITER) for o in rows]


def owned_rows(
    rows: Iterable[DeviceMapRow], parts: Iterable[Mapping[str, str]], files: devices.Files
) -> tuple[list[MasterCells], list[MasterCells]]:
    """(the rows with the owner's values over them, the same rows as generated): build()'s and lower_level_switch_rows'
    `rows` (the device-map form) and `parts` (already master rows: parts, and the lower level's blocks and detectors) in
    the master's form, each with the field row of its id in the field file of `files` over it
    (device_map_rows.owner_over, hartlib.layout.devices.KEY), the same way on every level. A virtual JMRI name stays the
    generated one (hartlib.layout.level_devices) unless the owner's row gives a jmri_name (its assignment then the name's
    unless the row gives one: a device swapped in by its row, ADR-028). A row with no field row is as build() gave
    it. master_outputs follows renames over both. Every block row but a helix block's gets its bean names
    (block_beans)."""
    field = devices.field_index(files)
    made = block_beans(master_rows(rows) + [dict(p) for p in parts])
    out: list[Mapping[str, str]] = []
    for r in made:
        f = field.get(devices.key_of(r))
        out.append(owner_over(r, f) if f is not None else r)
    return follow_swaps(out, field), made


def is_numbered(row: Mapping[str, str]) -> bool:
    """Whether master row `row` is a block block_numbering.csv numbers: a main or upper block but a helix block."""
    return row["layer"] == "block" and row["level"] in block_numbering.LEVELS and row["role"] != "helix"


def block_beans(rows: Iterable[MasterCells], numbering_path: Path | None = None) -> list[MasterCells]:
    """`rows` (main and upper master rows, as generated) with each block row's jmri_name and layout_block, a helix
    block's left out (its beans are the lower level's): the numbers block_numbering.csv gives
    (hartlib.layout.block_numbering.read and bean_names: today's numbers until the levels are wired for good). They are
    numbered over the generated names, not the owner's, so an owner's rename in the field file keeps a block's numbers
    (sorting the owner's names would shift every block after a rename with no numbered_as row). Its assignment becomes
    virtual (an internal name) and its description is written again. `numbering_path`: block_numbering.csv (default the
    repo's). MapError on a numbering problem."""
    rows = list(rows)
    names = {(r["level"], r["id"]): r["user_name"] for r in rows if is_numbered(r)}
    try:
        numbering = block_numbering.read(numbering_path or block_numbering.PATH, names)
        beans = block_numbering.bean_names(names.values(), numbering)
    except block_numbering.NumberingError as exc:
        raise MapError(str(exc)) from exc
    out = []
    for r in rows:
        if is_numbered(r):
            r = dict(r)
            r["jmri_name"], r["layout_block"] = beans[r["user_name"]]
            r["assignment"] = devices.assignment_of(r["jmri_name"])
            r["description"] = devices.describe(r)
        out.append(r)
    return out


def _beans(n: int) -> Beans:
    return Beans(f"IB:AUTO:{n:04d}", f"ILB{n}")


def part_bean_names(
    parts: Iterable[str], prior: Mapping[str, tuple[str, str]], taken: Iterable[str]
) -> dict[str, Beans]:
    """{part: (jmri_name, layout_block)} of the lower level's parts, each a JMRI block of its own on its block's
    occupancy sensor: the names its row has (`prior`: {part: (jmri_name, layout_block)}), else, in name order, the next
    number n from PART_BLOCK_FIRST up with neither IB:AUTO:<nnnn> nor ILB<n> in `taken` (every other bean's names), so a
    name never shifts. MapError on a row with one of the two names only, or a name another bean has."""
    out: dict[str, Beans] = {}
    bad: list[str] = []
    used = set(taken)
    parts = sorted(parts, key=natural)
    for p in parts:
        if p not in prior:
            continue
        jn, lb = prior[p]
        if bool(jn) != bool(lb):
            bad.append(f"{p}: its row has a jmri_name or a layout_block, not both")
        elif jn:
            clash = [x for x in (jn, lb) if x in used]
            if clash:
                bad.append(
                    f"{p}: its row has {'jmri_name' if clash[0] == jn else 'layout_block'} {clash[0]}, which "
                    "another bean has"
                )
            out[p] = Beans(jn, lb)
            used |= {jn, lb}
    if bad:
        raise MapError("; ".join(bad))
    n = PART_BLOCK_FIRST
    for p in parts:
        if p in out:
            continue
        while used & set(_beans(n)):
            n += 1
        out[p] = _beans(n)
        used |= set(out[p])
    return out


@functools.lru_cache(maxsize=4)
def _bean_names_in(text: str) -> frozenset[str]:
    """The block and layout block names in `text`. Cached on the text itself, so a rewritten file is scanned again."""
    return frozenset(BEAN_NAME.findall(text))


def taken_bean_names(master: Iterable[Mapping[str, str]]) -> set[str]:
    """Every name a bean has but the ones this script numbers (the lower level's generated block rows: its parts', and a
    block's with no field row): the master's other rows (system_name, jmri_name, layout_block; a field row's are the
    owner's), and the template's and the parked snapshot's block and layout block names
    (hartlib.layout.tables_build.TEMPLATE, hartlib.layout.parked.PARKED_XML), so a new number is free everywhere."""
    from hartlib.layout import parked
    from hartlib.layout import tables_build

    out = {
        r[c]
        for r in master
        if not (r["level"] == LOWER_LEVEL and r["layer"] == "block" and r["written_by"] == WRITER)
        for c in ("system_name", "jmri_name", "layout_block")
        if r[c]
    }
    for path in (tables_build.TEMPLATE, parked.PARKED_XML):
        out |= _bean_names_in(path.read_text(encoding="utf-8"))
    return out


def lower_level_part_names(files: devices.Files | None = None) -> NameMemory:
    """({block ID: Beans} of block_numbering.csv's level 1 rows (block_numbering.lower_level_numbers), every other
    bean's names): what part_bean_names numbers by, every name taken (taken_bean_names) so a new number is free.
    MapError on a bad row."""
    f = files or builder().device_files()
    try:
        mine = {i: _beans(n) for i, n in block_numbering.lower_level_numbers().items()}
    except block_numbering.NumberingError as exc:
        raise MapError(str(exc)) from exc
    # both files as written, not their merge: a field row the owner just removed leaves a generated row that no
    # longer merges, and this build is what writes it again
    return NameMemory(mine, taken_bean_names(list(devices.generated_rows(f)) + list(devices.field_rows(f))))


def check_numbers_kept(rows: Iterable[Mapping[str, str]], names: NameMemory) -> None:
    """MapError when a part of the lower level's `rows` has no level 1 row in block_numbering.csv, naming the row to
    add, or a level 1 row names no block numbered here (a part, or a block the owner gives no bean names: a virtual
    row)."""
    file = block_numbering.PATH.name
    numbered = {r["id"]: r for r in rows if r["layer"] == "block" and r["assignment"] == "virtual"}
    orphaned = sorted(names.mine.keys() - numbered.keys(), key=natural)
    bad = [
        f"{i} has no number in {file}; "
        + (
            "if its id changed, move its old row's id to the new id"
            if orphaned
            else f"add its row: id {i}, number {numbered[i]['layout_block'].removeprefix('ILB')}"
        )
        for i in sorted(numbered.keys() - names.mine.keys(), key=natural)
        if numbered[i]["part_of"]
    ]
    bad += [
        f"{file} numbers {i}, which is no lower level block the builder numbers; take the row out or give its new id"
        for i in orphaned
    ]
    if bad:
        raise MapError("lower level parts: " + "; ".join(bad))


def startup_thrown(bands: Bands) -> frozenset[str]:
    """The switch numbers of the main and upper levels (not le_common.LOWER_LEVELS: the lower level's turnouts are the
    field's) whose virtual turnout starts Thrown: those whose main route runs through leg C and not leg B, so every
    virtual turnout lines the main line when the tables load (227 and 229 at the peninsula loop).
    A double crossover or a crossover half stays Closed (straight through). bean_cells writes it as the turnout
    row's start, which hartlib.layout.tables_build's startup LogixNG sets."""
    out: set[str] = set()
    for (_title, band, _opts), level in zip(bands, le_common.band_levels(bands)):
        if level in le_common.LOWER_LEVELS:
            continue
        for d in band["nodes"].values():
            if d["kind"] != "switch":
                continue
            main = {
                p: bool(sid and band["strands"][sid]["main"])
                for p in "BC"
                for sid in [d["ins"].get(p) or d["outs"].get(p)]
            }
            if main["C"] and not main["B"]:
                out.add(railroad.switch_number(d["label"]))
    return frozenset(out)


def check_switch_ids(rows: Iterable[Mapping[str, str]]) -> None:
    """Every switch number in a lower level turnout, LCC alias or feedback ID is a switch the drawing has: it has an OS
    block ID (os:<n>, or a crossover half's os:<n>:...) among `rows`. lower_level_switch_rows makes those rows for the
    switches of the plan graph (lower_level_switches), the drawing's blocks come from the solved plan: this holds the
    two to each other. MapError naming each that is not."""
    rows = list(rows)
    drawn = {r["id"].split(":")[1] for r in rows if r["layer"] == "block" and r["id"].startswith("os:")}
    stray = sorted(
        {r["id"] for r in rows if r["layer"] in ("turnout", "fb") and r["id"].split(":")[1] not in drawn},
        key=railroad.natural,
    )
    if stray:
        raise MapError(f"lower level device IDs {', '.join(stray)} name a switch the plan does not draw")


def check_lower_level_bindings(rows: Iterable[Mapping[str, str]], made: Iterable[Mapping[str, str]]) -> None:
    address = {devices.key_of(r): r["system_name"] for r in made}
    bad = [
        f"{devices.FIELD_FILE}: lower level {r['layer']} {r['user_name']} (id {r['id']}): its jmri_name "
        f"{r['jmri_name']!r} is neither its address nor its user name; change jmri_name and user_name together, or "
        f"clear jmri_name to bind it by its address {address[devices.key_of(r)]}"
        for r in rows
        if r["level"] == railroad.LOWER_LEVEL
        and r["id"].startswith(("switch:", "fb:"))
        and r["jmri_name"] not in (address[devices.key_of(r)], r["user_name"])
    ]
    if bad:
        raise MapError("; ".join(bad))


def check_virtual(rows: Iterable[Mapping[str, object]]) -> None:
    """The rows' virtual names follow hartlib.layout.level_devices (hartlib.layout.railroad.check_virtual_names, which
    `python3 -m hartlib.layout.railroad check` also holds the written file to); MapError naming each problem."""
    # the rows as generated, each with its id: a turnout's switch number and a block's detector are read by ID
    bad = railroad.check_virtual_names(DeviceRow.from_dict(dict(r)) for r in rows)
    if bad:
        raise MapError("; ".join(bad))
