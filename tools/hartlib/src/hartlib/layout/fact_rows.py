"""A fact file's rows read strictly: the CSV read the fact readers share (wiki/pipelines/switch-facts.md)."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from ..core.errors import FactsError
from ..core.files import open_text
from .levels import MAIN_UPPER, Level, parse_level

if TYPE_CHECKING:
    from .devices import Index  # why: master_at imports devices when it runs, as the module did; only mypy reads this


def _where(path: Path, line: int) -> str:
    return f"{path.name} line {line}"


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


class _Lines:
    """The lines of an open file, counted: `first` is the number of the first line that is not blank since it was
    last set to 0, which is where the row the csv reader returns next starts (a quoted field can span lines)."""

    def __init__(self, fh: Iterator[str], count: int) -> None:
        self.fh, self.count, self.first = fh, count, 0

    def __iter__(self) -> _Lines:
        return self

    def __next__(self) -> str:
        text = next(self.fh)
        self.count += 1
        if not self.first and text.strip("\r\n"):
            self.first = self.count
        return text


def read_rows(
    path: Path, required: Iterable[str], *, optional: Iterable[str] = (), note: bool = False
) -> list[tuple[int, dict[str, str]]]:
    """(line, row) for each row of a CSV: the `required` and `optional` columns only, values stripped. The header
    must hold every required column; other columns are allowed and left out. An optional column missing from the
    header, or from the end of a short row, reads as "". `note`: the first line is a `# ` note saying where the file
    came from. A row with more fields than the header, or without a required field, stops. A row's line is its first
    line, for a row whose quoted field spans lines."""
    required, optional = list(required), [c for c in optional if c not in required]
    try:
        fh = open_text(path)
    except OSError as exc:
        raise FactsError(f"{path}: cannot read it ({exc.strerror})") from exc
    with fh:
        if note and not fh.readline().startswith("# "):
            raise FactsError(f"{_where(path, 1)}: the note line (# ...) saying where the file came from")
        lines = _Lines(fh, 1 if note else 0)
        reader = csv.DictReader(lines)
        header = list(reader.fieldnames or [])
        lines.first = 0
        missing = [c for c in required if c not in header]
        if missing:
            raise FactsError(f"{path.name}: no column {', '.join(missing)} (the header is {','.join(header)})")
        out = []
        for row in reader:
            line, lines.first = lines.first, 0
            short = [c for c in required if row.get(c) is None]
            if None in row or short:
                raise FactsError(
                    f"{_where(path, line)}: {len(header)} fields ({','.join(header)}), not "
                    f"{sum(v is not None for k, v in row.items() if k is not None) + len(row.get(None) or [])}"
                )
            out.append((line, {c: (row.get(c) or "").strip() for c in required + optional}))
        return out


def _int(value: str, where: str, what: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise FactsError(f"{where}: {what} is a whole number, not {value!r}") from exc


def _level(value: str, where: str) -> Level:
    """A main or upper level (parse_level with MAIN_UPPER)."""
    return parse_level(value, where, MAIN_UPPER)


def natural(name: str) -> list:
    """Sort key that orders the numbers in a name as numbers ("Switch 9" before "Switch 101")."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]
