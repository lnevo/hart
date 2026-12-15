"""The device master for all three levels: devices_generated.csv and devices_field.csv, merged into one view.

The master holds one row per railroad device (ADR-029 and its amendment). It is two files under
jmri/layouts/hart/data: devices_generated.csv, every row the builders make (written by them alone, through
outputs_after), and devices_field.csv, the owner's cells, each row keyed by its device ID on its level (KEY: level,
id; ADR-033) and holding its layer and FIELD_COLUMNS only (the user name is an owner's cell like the rest), plus
the level-less devices a Store split takes in (full rows, keyed by layer and user name). load() and index() merge them
(merge: a non-empty field cell wins; a field row whose ID no generated row has is an error), so readers see one
master. A builder reads the owner's cells from field_index(), never back from its own last output; the one
read-back it makes is its name memory (allocated_names). Before the split the master was one file, devices.csv.
Staging, main and upper are one structure; a level differs only in column values. devices.columns.csv describes every
column, and a test holds the two files to each other both ways. Every reader gets its rows from the master (load,
device_map_lines below); a cp cell holds place ids, which readers see as names (hartlib.layout.places). The two device maps,
the public name map and its six pnm_ columns are gone (R9e, ADR-029): their facts are in the master's own columns.

The master's values.
- level 1 staging, 2 main, 3 upper. layer: turnout, fb, block, occupancy, mast, head, sensor.
- assignment: field (the physical device is in JMRI: jmri_name is system_name), virtual (an internal stand-in; the
  system_name, if any, is the planned device), none (no JMRI name from this row), spare (a detector with no block).
- role: what the device is (ROLES). Readers test it, never a name prefix.
- cats_discipline: a field cell of the block rows the CATS desks bind, one of CATS_DISCIPLINES (CTC, YARD); empty
  elsewhere. hartlib.layout.occupancy_bindings reads it.
- id: the device's key from the plan, not its name (hartlib.layout.device_ids, ADR-033): a generated column, set on every
  row with a level and unique on its level; empty on a Store's level-less row. Every field row with a level is keyed
  by it (KEY), so a rename touches no key; the name store (hartlib.layout.track_names) reads a field block row's name by it.
- user_name: the generated file names every row; a field row's user_name is the owner's name, which the merged view
  shows. A builder gives it as the row's name (staging's builders take it from the field row), and a write that
  renames a device lists the Operations Pro copies of the old name and warns on a mast (hartlib.layout.device_changes).
- written_by: the script that writes the row, one of WRITERS (the one place a later merge of builders changes);
  every row with a level has one, and only a Store's level-less device (the field file's) has none. A writer
  replaces only the rows that carry its name (outputs_after_rows), stops on a key another writer or a Store's device
  holds, and cannot drop a key the field file names (merge: rename or remove the field row).

Row order is level, layer (LAYERS), then the writer (WRITERS order; a Store's level-less rows after every level),
then the order the writer gave, so a rebuild changes only its own rows and `check` can hold each file to it. The
main and upper block numbers (hartlib.layout.block_numbering, written into the rows by build_device_map.py) and the mast
numbers are set by their writers, not here. The code is in device_schema, device_merge, device_read, device_writes.

    python3 -m hartlib.layout.devices check         # the master and its dictionary are valid

Every failure is a FactsError naming the file and row (DevicesError is the same class, the name its callers catch).
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from . import places
from .device_describe import assignment_of, describe  # noqa: F401  re-exported
from .device_merge import (  # noqa: F401  re-exported
    BLOCK_REFS,
    check_field,
    check_generated,
    fill_occupancy,
    follow_renames,
    gone_text,
    is_templated,
    merge,
    redundant,
    unmerge,
)
from .device_read import (  # noqa: F401  re-exported (tests clear _read's and _merged's caches)
    _merged,
    _read,
    allocated_names,
    as_device_rows,
    field_index,
    field_rows,
    generated_rows,
    load,
    load_names,
    parse,
)
from .device_rows import row_cells
from .device_schema import (  # noqa: F401  re-exported
    ASSIGNMENTS,
    CATS_DISCIPLINES,
    COLUMNS,
    FIELD,
    FIELD_COLUMNS,
    FIELD_FILE,
    FIELD_HELD,
    GENERATED_FILE,
    KEY,
    LAYERS,
    LEVELS,
    LINE_ROLES,
    LIST,
    MASTER,
    MASTER_FILE,
    NAME_KEY,
    OCCUPANCY_MARK,
    OCCUPANCY_TEXT,
    ONE_FILE,
    OS_ROLES,
    OUT_OF_MAPS,
    ROLES,
    START,
    TURNOUT_IDS,
    WRITERS,
    Assignment,
    DevicesError,
    Files,
    Layer,
    Role,
    RowKey,
    check_rows,
    column_file,
    cp_list,
    field_path,
    is_os,
    is_unplaced,
    key_of,
    key_text,
    master_path,
    name_key,
    places_of,
    row_rank,
    row_role,
    row_text,
)
from .device_writes import (  # noqa: F401  re-exported (device_map_masts reads _NODE_TEXT)
    _NODE_TEXT,
    comment_of,
    device_map_row,
    device_map_rows,
    master_row,
    master_text,
    one_file_copy,
    outputs_after,
    outputs_after_rows,
    pair_copy,
    replace_rows,
    stale_message,
    texts,
    write_all,
    write_field,
    write_generated,
    write_one_file,
)
from ..core.errors import HartlibError
from .levels import LevelText  # noqa: F401  re-exported
from .railroad_facts import (  # noqa: F401  re-exported
    DEVICE_COLUMNS,
    DEVICE_LIST,
    MASTER_COLUMNS,
    NAME_LAYERS,
    FactsError,
    MasterRow,
)

place = places.of  # a row's place by name: its cp, a turnout's from the switch lists (it has no cp)


# ---------------------------------------------------------------- reading


def device_map_lines(
    levels: tuple[str, ...], source: Files | Path | str | None = None
) -> list[tuple[int, dict[str, str]]]:
    """(place in the merged view, device-map row; a message names it by at(), never the number) of each row of `levels` outside OUT_OF_MAPS, in master order: the rows the
    old device map of those levels held, in its form plus `role`, a turnout's cp its place. The one way a reader gets them."""
    lists = places.lists_beside(source)  # a copy's turnouts take the copy's switch lists
    return [
        (r.line, {**device_map_row(r), "cp": place(r, lists), "role": r.role})
        for r in load(source)
        if r.level_cell in levels and r.role not in OUT_OF_MAPS
    ]


def user_names(source: Files | Path | str | None = None) -> Mapping[tuple[str, str], str]:
    """{(level, id): user name} of every row with a level, from the merged view (the owner's name wins): the name
    store's answer for a device ID. The data files keyed by ID (wiring.csv, block_lengths.csv, block_numbering.csv,
    block_overrides.csv, mast_cells.csv) read their names here, so a rename in the field file
    reaches them with no row of theirs changed."""
    return MappingProxyType({(r.level_cell, r.id): r.user_name for r in load_names(source) if r.level and r.id})


def name_of(names: Mapping[tuple[str, str], str], level: str, ident: str, where: str) -> str:
    """The user name of device `ident` on `level` in `names` (user_names). DevicesError naming `where` (a file and
    line) when the device master has no such device: an ID the plan no longer has (decision 3: the owner moves the
    row to the new ID or drops it)."""
    try:
        return names[(str(level), ident)]
    except KeyError as exc:
        raise DevicesError(
            f"{where}: {ident} is no level {level} device of the device master (a new export dropped "
            "it, or the ID is mistyped: give the device's id column)"
        ) from exc


def part_lines(levels: tuple[str, ...], source: Files | Path | str | None = None) -> list[tuple[int, dict[str, str]]]:
    """(line of the master, row) of each part of `levels` (role part: a piece of track inside another block, part_of
    naming it), which the device maps leave out (OUT_OF_MAPS), in master order."""
    return [(r.line, r.cells()) for r in load(source) if r.level_cell in levels and r.role == "part"]


@dataclass(frozen=True)
class Index:
    """The master's rows by (layer, user name), each with its place in the merged view (an id, never a file line: the
    view is two files): the one lookup for a reader that holds a device's name and needs its row's facts (role,
    level, layer). Messages name a row by where(): its key and the file that holds the owner's cells or the
    builder's. Built by index()."""

    path: Path
    by_key: Mapping[tuple[str, str], tuple[tuple[int, MasterRow], ...]]
    lines: tuple[tuple[int, MasterRow], ...]
    field_keys: frozenset = frozenset()  # the keys devices_field.csv has a row of

    def rows(self, layer: str, name: str) -> tuple[tuple[int, MasterRow], ...]:
        """(line, row) of every row of `layer` named `name`: one per level the device is on (a helix block is a row
        on staging and one on its main or upper level). DevicesError when there is none."""
        got = self.by_key.get((layer, name))
        if not got:
            raise DevicesError(f"{self.path.name}: no {layer} row {name!r}")
        return got

    def role(self, layer: str, name: str) -> str:
        """The role of the `layer` device `name`. DevicesError when it has no row, a row with no role, or rows on two
        levels that give it different roles (naming their lines)."""
        got = self.rows(layer, name)
        roles = {row_role(r, self.where(r)) for _n, r in got}
        if len(roles) != 1:
            raise DevicesError(
                f"{'; '.join(self.where(r) for _n, r in got)}: {layer} {name!r} has "
                f"roles {', '.join(sorted(roles))}; its rows give it one"
            )
        return roles.pop()

    def is_os(self, block: str) -> bool:
        """Whether block `block` runs through a switch's points (OS_ROLES), by its role."""
        return self.role("block", block) in OS_ROLES

    def has(self, layer: str, name: str) -> bool:
        """Whether the master holds a `layer` row named `name` (placed or not)."""
        return (layer, name) in self.by_key

    def is_unplaced(self, layer: str, name: str) -> bool:
        """Whether every `layer` row named `name` is a device not on the layout yet (is_unplaced: no level, no role,
        kept by its jmri_bean). DevicesError when there is no such row."""
        return all(is_unplaced(r) for _n, r in self.rows(layer, name))

    def where(self, row: MasterRow | Mapping[str, str]) -> str:
        """ "devices_field.csv: Track 12 (level 1, block)" for the master's row with `row`'s name key, for a message:
        the field file when it has a row of that row's key (the owner's cells), else the generated file; the generated
        file's name alone when the master has no such row (a caller's own row, as in a test)."""
        k = tuple(row_cells(row).get(c, "") for c in NAME_KEY)
        got = [r for _n, r in self.by_key.get((k[1], k[2]), ()) if r.level_cell == k[0]]  # k is text
        if not got:
            return self.path.name
        return f"{FIELD_FILE if key_of(got[0]) in self.field_keys else self.path.name}: {key_text(k)}"

    def names(self, layer: str, roles: Iterable[str] | None = None, levels: Iterable[str] | None = None) -> list[str]:
        """The user names of the `layer` rows (of `roles` and `levels` when given), in master order, each once. With
        `roles`, a device not on the layout yet (is_unplaced: it has no role) is left out."""
        roles = None if roles is None else frozenset(roles)
        levels = None if levels is None else frozenset(levels)
        out: dict[str, None] = {}
        for n, r in self.lines:
            if r.layer != layer or (levels is not None and r.level_cell not in levels):
                continue
            if roles is not None and (r.level is None or r.role not in roles):  # a row with a level has its role
                continue
            out.setdefault(r.user_name, None)
        return list(out)


_INDEXES: dict[int, tuple[tuple[MasterRow, ...], Index]] = {}


def index(files: Files | Path | str | None = None) -> Index:
    """The Index of the master (or of `files`, a copy), built once per file state: load() returns the same rows for
    the same bytes, and the index is kept with them."""
    path = Files.of(files).master
    rows = load(files)
    kept = _INDEXES.get(id(rows))
    if kept is not None and kept[0] is rows and kept[1].path == path:
        return kept[1]
    lines = tuple((r.line, r) for r in rows)
    by_key: dict[tuple[str, str], list[tuple[int, MasterRow]]] = {}
    for n, r in lines:
        by_key.setdefault((r.layer, r.user_name), []).append((n, r))
    out = Index(
        path,
        MappingProxyType({k: tuple(v) for k, v in by_key.items()}),
        lines,
        frozenset(key_of(r) for r in field_rows(files)),
    )
    _INDEXES[id(rows)] = (rows, out)
    while len(_INDEXES) > 8:  # as many file states as _read keeps
        del _INDEXES[next(iter(_INDEXES))]
    return out


def at(row: MasterRow | Mapping[str, str], files: Files | Path | str | None = None) -> str:
    """Where a master row is, for a message: "devices_field.csv: Track 12 (level 1, block)" (Index.where)."""
    return index(files).where(row)


def read_dictionary(path: Path) -> dict[str, str]:
    """{column: description} of devices.columns.csv; DevicesError unless the header is column,file,description (with or
    without check_data.py's rule columns), every master column once, each described, and its file column_file's."""
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
    except OSError as exc:
        raise DevicesError(f"{path}: cannot read it ({exc.strerror})") from exc
    if ",".join(next(iter(rows), [])) not in (
        (head := "column,file,description"),
        head + ",type,required,key,refs,values",
    ):
        raise DevicesError(f"{path.name}: the header is {head}, alone or with type,required,key,refs,values")
    out, bad = {}, []
    for line, r in enumerate(rows[1:], 2):
        if len(r) != len(rows[0]):
            bad.append(f"line {line}: {len(r)} fields, expected {len(rows[0])}")
        elif r[0] in out:
            bad.append(f"line {line}: {r[0]} is described twice")
        elif not r[2].strip():
            bad.append(f"line {line}: {r[0]} has no description")
        elif r[0] in COLUMNS and r[1] != column_file(r[0]):
            bad.append(f"line {line}: {r[0]} is in file {column_file(r[0])!r}, not {r[1]!r}")
        else:
            out[r[0]] = r[2]
    bad += [f"{c} is a master column with no description" for c in COLUMNS if c not in out]
    bad += [f"{c} is described but is no master column" for c in out if c not in COLUMNS]
    if bad:
        raise DevicesError(f"{path.name}: " + "; ".join(bad))
    return out


# ---------------------------------------------------------------- the checks


def _unplaced_problems(r: Mapping[str, str]) -> list[str]:
    """What a level-less row breaks: it carries its beans (jmri_bean), is a field device by its own system name, and
    has no cp, role, writer or other level's facts."""
    from . import jmri_bean  # jmri_bean reads this module's rows
    from . import tables, tables_sections

    bad = []
    if not r["jmri_bean"]:
        return ["level is one of " + ", ".join(LEVELS) + ", or empty for a device kept by its jmri_bean"]
    if r["assignment"] != "field" or not r["jmri_name"] or r["system_name"] != r["jmri_name"]:
        bad.append("a level-less device is assignment field with system_name equal to jmri_name")
    set_cols = [
        c
        for c in (
            "cp",
            "role",
            "id",
            "written_by",
            "wiring",
            "part_of",
            "blocks",
            "detector",
            "stop",
            "switch",
            "facing",
            "protects",
            "dir",
            "cats_discipline",
        )
        if r[c]
    ]
    if set_cols:
        bad.append(f"a level-less device has no {', '.join(set_cols)} (they come with its level)")
    try:
        beans = jmri_bean.row_beans(r)
    except tables_sections.TablesBuildError as exc:
        return bad + [str(exc).split(": ", 2)[-1]]
    names = {tables.system_name(el) for _, el in beans}
    own = {r["jmri_name"], r["layout_block"]} - {""}
    if r["jmri_name"] not in names:
        bad.append(f"jmri_bean holds no bean named {r['jmri_name']!r}")
    if names - own:
        bad.append(f"jmri_bean holds beans of other names ({', '.join(sorted(names - own))})")
    return bad


# ---------------------------------------------------------------- the check


def stale(files: Files | None = None) -> list[str]:
    """What is wrong with the master: [] when it and its dictionary check and every row the old-form readers take
    converts to that form and back (a DevicesError otherwise, naming the row). A device not on the layout yet
    (is_unplaced: a Store's, with no level and no role) is on no device map, so it is left out as OUT_OF_MAPS is."""
    f = files or Files.here()
    rows = load(f)
    read_dictionary(f.dictionary)
    out = []
    for r in rows:
        if r.role in OUT_OF_MAPS or r.level is None:
            continue
        try:
            master_row(device_map_row(r) | {"role": r.role, "id": r.id}, r.written_by, r.cells())
        except DevicesError as exc:
            out.append(str(exc))
        except (KeyError, ValueError) as exc:
            out.append(f"level {r.level_cell} {r.layer} {r.user_name}: cannot be read in the device-map form ({exc!r})")
    return out


def mast_name_problems() -> tuple[list[str], str]:
    """The lever-plan breaks of the masts' names (hartlib.layout.level_masts.name_report) as problems, since every mast passed
    when the check came in (data review ruling 11), and what was checked. The report in docs/ is not read here."""
    from . import level_masts

    _, found, (live, retired) = level_masts.name_report()
    return (
        [f"{b.mast}: breaks the {b.rule} rule, expects {b.expects}" for b in found],
        f"{live} masts and {retired} retired masts hold the lever plan",
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m hartlib.layout.devices", description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=("check",))
    ap.parse_args(argv)
    f = Files.here()
    try:
        problems, masts = stale(f), ""
        for p in problems:
            print(p, file=sys.stderr)
        if not problems:
            for w in redundant(generated_rows(f), field_rows(f)):
                print(f"warning: {w}", file=sys.stderr)
            problems, masts = mast_name_problems()
            for p in problems:
                print(p, file=sys.stderr)
        if not problems:
            field = f.field.name if f.field is not None else "no field file"
            print(f"{f.master.name} with {field}: {len(load(f))} rows; its dictionary agrees; {masts}")
        return 1 if problems else 0
    except HartlibError as exc:  # DevicesError, or hand_lists' HandListError from the mast-name check
        print(f"devices.py: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
