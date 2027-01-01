"""Device master: its files read, merged and looked up (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from ..core.errors import FactsError
from ..core.files import read_bytes
from . import names, permanent_numbers, places
from .device_merge import check_field, check_generated, merge
from .device_row_checks import check_rows
from .device_rows import DEVICE_COLUMNS, MasterRow, row_cells
from .device_schema import (
    COLUMNS,
    FIELD_FILE,
    MASTER_FILE,
    NAME_KEY,
    OS_ROLES,
    OUT_OF_MAPS,
    DevicesError,
    Files,
    is_unplaced,
    key_of,
    key_text,
    places_of,
    row_role,
    row_text,
)


@lru_cache(maxsize=16)
def _read(name: str, data: bytes, table: places.Table) -> tuple[Mapping[str, str], ...]:
    """The rows of one file's bytes (the generated or the field file: one header), cp cells named by `table`
    (places_of). Cached on the bytes themselves and the Table (one per content of the two lists), so a write of the
    same size in the same clock tick, or a changed list, can never return stale rows."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DevicesError(f"{name}: not UTF-8 text ({exc.reason} at byte {exc.start})") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or tuple(header) != COLUMNS:
        raise DevicesError(f"{name}: the header is not the master's columns ({', '.join(COLUMNS)}); got {header}")
    rows = []
    for line, fields in enumerate(reader, 2):
        if len(fields) != len(COLUMNS):
            raise DevicesError(f"{name} line {line}: {len(fields)} fields, expected {len(COLUMNS)}")
        rows.append(MappingProxyType(table.with_names(dict(zip(COLUMNS, fields)), f"{name} line {line}")))
    return tuple(rows)


def _read_file(path: Path) -> tuple[Mapping[str, str], ...]:
    try:
        data = read_bytes(path)
    except OSError as exc:
        raise DevicesError(f"{path}: cannot read it ({exc.strerror})") from exc
    return _read(path.name, data, places_of(path))


def generated_rows(files: Files | Path | str | None = None) -> tuple[Mapping[str, str], ...]:
    """The generated file's rows as written (field cells empty), unmerged. Two uses only: a writer keeps the other
    writers' rows (outputs_after), and a builder's name memory (allocated_names): the numbers it gave before, so a
    generated name never shifts. A builder never takes an owner's cell from here."""
    f = Files.of(files)
    rows = _read_file(f.master)
    if f.field is not None:
        check_generated(rows, f.master.name)
    return rows


def allocated_names(
    levels: Iterable[str], layer: str, roles: Iterable[str] | None = None, files: Files | Path | str | None = None
) -> dict[str, Mapping[str, str]]:
    """{user name: generated row} of the `layer` rows of `levels` (and `roles`) as the builders last wrote them: the
    one read-back a builder makes of its own output (ADR-029 amendment), for the names it numbered itself (a virtual
    mast's ordinal), so a rebuild gives every one the number it had. Never an owner's cell: those are field_index's."""
    levels, roles = frozenset(levels), None if roles is None else frozenset(roles)
    return {
        r["user_name"]: r
        for r in generated_rows(files)
        if r["level"] in levels and r["layer"] == layer and (roles is None or r["role"] in roles)
    }


def field_rows(files: Files | Path | str | None = None) -> tuple[Mapping[str, str], ...]:
    """The field file's rows, checked (check_field); () for a copy with no field file."""
    f = Files.of(files)
    if f.field is None:
        return ()
    rows = _owner_rows(_owner_file(f), places_of(f.field))
    check_field(rows, f.field.name)
    return rows


def as_typed(rows: Iterable[Mapping[str, str]], files: Files) -> list[dict[str, str]]:
    """`rows` (field_rows' form) as the field file holds them: a cell that still reads as the file's own does keeps
    its permanent number."""
    if files.field is None or not files.field.is_file():
        return [dict(r) for r in rows]
    typed = _read_file(files.field)
    held = {key_of(now): (now, was) for now, was in zip(_owner_rows(_owner_file(files), places_of(files.field)), typed)}
    out = []
    for r in rows:
        now, was = held.get(key_of(r), (r, r))
        out.append({c: was[c] if v == now[c] else v for c, v in r.items()})
    return out


def field_index(files: Files | Path | str | None = None) -> Mapping[tuple[str, ...], Mapping[str, str]]:
    """{(level, id): field row} of the field file's keyed rows (those with a level, KEY): the owner's cells, the one
    place a builder reads them from (it never reads them back from its own last output)."""
    return MappingProxyType({key_of(r): r for r in field_rows(files) if r["level"]})


class _OwnerFile(NamedTuple):
    """The field file's name and bytes, with the permanent numbers its rows are joined by (their bytes too, so a
    cache keyed on it follows both files)."""

    name: str
    data: bytes
    numbers: Path
    numbers_data: bytes


def _owner_file(f: Files) -> _OwnerFile:
    if f.field is None:
        raise DevicesError(f"{f.master}: a one-file copy has no field file")
    numbers = permanent_numbers.beside(f.master.parent)
    try:
        return _OwnerFile(f.field.name, read_bytes(f.field), numbers, read_bytes(numbers))
    except OSError as exc:
        raise DevicesError(f"{exc.filename}: cannot read it ({exc.strerror})") from exc


@lru_cache(maxsize=16)
def _owner_rows(owner: _OwnerFile, table: places.Table) -> tuple[Mapping[str, str], ...]:
    rows = _read(owner.name, owner.data, table)
    try:
        return tuple(map(MappingProxyType, permanent_numbers.with_ids(rows, permanent_numbers.read(owner.numbers))))
    except FactsError as exc:
        raise DevicesError(f"{owner.name}: {exc}") from exc


@lru_cache(maxsize=8)
def _merged(
    gname: str, gdata: bytes, field: _OwnerFile | None, table: places.Table, comments: bool = True
) -> tuple[MasterRow, ...]:
    generated = _read(gname, gdata, table)
    (check_rows if field is None else check_generated)(generated, gname)  # a one-file copy holds every cell
    if field is None:
        return as_device_rows(generated, gname)
    return as_device_rows(merge(generated, _owner_rows(field, table), (gname, field.name), comments), gname)


def as_device_rows(rows: Iterable[Mapping[str, str]], name: str = MASTER_FILE) -> tuple[MasterRow, ...]:
    """Checked rows of the merged view as DeviceRow (MasterRow for a Store's level-less row), at their place in it."""
    return tuple(MasterRow.from_master(r, n, f"{name} row {n} ({row_text(r)})") for n, r in enumerate(rows, 2))


def parse(text: str, name: str = MASTER_FILE, files: Files | None = None) -> tuple[MasterRow, ...]:
    """The merged rows of a generated file's text (one outputs_after gives, before it is written) with `files`'
    field file (none, or a Files with no field file: the text holds every cell), checked as load checks the files.
    DevicesError naming the file on any problem."""
    table = places_of(files)
    if files is None or files.field is None:
        return _merged(name, text.encode("utf-8"), None, table)
    return _merged(name, text.encode("utf-8"), _owner_file(files), table)


def load(files: Files | Path | str | None = None) -> tuple[MasterRow, ...]:
    """The master's rows (DeviceRow; MasterRow for a Store's level-less one): the generated file merged with the field
    file (merge), checked (check_rows), cached on both files' bytes. `files` is the Files of a copy, or a master's path
    (Files.of). A bad row ANYWHERE stops the load (check_rows names its key and file). DevicesError on any problem."""
    return _load(files, True)


# why: a writer reads names before it fills a reworded templated comment; a stale one must not stop it (ADR-029).
def load_names(files: Files | Path | str | None = None) -> tuple[MasterRow, ...]:
    return _load(files, False)


def _load(files: Files | Path | str | None, comments: bool) -> tuple[MasterRow, ...]:
    f = Files.of(files)
    try:
        gdata = read_bytes(f.master)
    except OSError as exc:
        raise DevicesError(f"{f.master}: cannot read it ({exc.strerror})") from exc
    table = places_of(f)
    if f.field is None:
        return _merged(f.master.name, gdata, None, table, comments)
    return _merged(f.master.name, gdata, _owner_file(f), table, comments)


# ---------------------------------------------------------------- what the readers take from the loaded rows


def _carries_dcc(r: Mapping[str, str]) -> bool:
    return r["role"] == "turnout" and r["assignment"] == "field"


def comment_of(row: MasterRow | Mapping[str, str]) -> str:
    """The JMRI comment of a master row: jmri_comment, else wiring, with the DCC group put in as the JMRI comment has
    it for a field turnout (hartlib.layout.names.jmri_comment). The one place a reader gets a row's comment."""
    r = row_cells(row)
    return r["jmri_comment"] or (names.jmri_comment(r["wiring"], r["dcc"]) if _carries_dcc(r) else r["wiring"])


def device_map_row(row: MasterRow | Mapping[str, str]) -> dict[str, str]:
    """The old-form device-map row of a master row: its comment is comment_of's."""
    r = row_cells(row)
    return {c: (comment_of(r) if c == "comment" else r[c]) for c in DEVICE_COLUMNS}


def device_map_lines(
    levels: tuple[str, ...], source: Files | Path | str | None = None
) -> list[tuple[int, dict[str, str]]]:
    """(place in the merged view, device-map row; a message names it by Index.where(), never the number) of each row of `levels` outside OUT_OF_MAPS, in master order: the rows the
    old device map of those levels held, in its form plus `role`, a turnout's cp its place. The one way a reader gets them."""
    lists = places.lists_beside(source)  # a copy's turnouts take the copy's switch lists
    return [
        (r.line, {**device_map_row(r), "cp": places.of(r, lists), "role": r.role})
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
        on the lower level and one on its main or upper level). DevicesError when there is none."""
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
