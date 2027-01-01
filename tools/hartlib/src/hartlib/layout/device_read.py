"""Device master: its files read and merged, load and parse (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from ..core.errors import FactsError
from ..core.files import read_bytes
from . import permanent_numbers, places
from .device_merge import check_field, check_generated, merge
from .device_rows import MasterRow
from .device_schema import COLUMNS, MASTER_FILE, DevicesError, Files, check_rows, key_of, places_of, row_text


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
