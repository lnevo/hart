"""The permanent number of every switch, mast and block (ADR-033, amendment of 2026-12-29), and the plan facts a switch
is recognised by in a new AnyRail plan.

    permanent_numbers.read()         # permanent_numbers.csv: {number: Numbered}, the retired ones too
    permanent_numbers.read_pieces()  # switch_pieces.csv: {number: its row}
    permanent_numbers.id_now(row, numbers, ...)  # the ID now of the device a hand file's row gives by number
    permanent_numbers.filled_rows(path, rows)    # a hand file's rows with the switch numbers and IDs of now

Both are written by jmri/build/schematic/build_permanent_numbers.py alone; their sidecars describe the columns."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from ..core.files import read_bytes
from . import device_ids, paths
from .fact_rows import FactsError, read_rows

NUMBERS = paths.LAYOUT_DATA / "schematic/permanent_numbers.csv"
PIECES = paths.LAYOUT_DATA / "schematic/switch_pieces.csv"
NUMBER = re.compile(r"(?<![A-Za-z0-9])N\d{4,}")
FREE_TEXT = ("notes", "note")
LEGS = "abcd"
PIECE_COLUMNS = (
    *("number", "guid", "element", "kind", "hand", "x", "y", "z"),
    *(f"{leg}_{what}" for leg in LEGS for what in ("to", "cm")),
)


class Numbered(NamedTuple):
    number: str
    kind: str  # switch, crossover, block, mast
    parts: str  # what it is, in permanent numbers; empty for a switch, which switch_pieces.csv recognises
    id: str  # its device ID now (hartlib.layout.device_ids); of a retired one, its last
    held: str  # yes when that ID was wired or in the owner's file at the last build
    retired: str  # the plan version that no longer had it


@lru_cache(maxsize=8)
def _numbers(path: Path, _data: bytes) -> Mapping[str, Numbered]:
    return MappingProxyType({r["number"]: Numbered(**r) for r in _rows(path, Numbered._fields)})


def _rows(path: Path, columns: Iterable[str]) -> list[dict[str, str]]:
    return [row for _line, row in read_rows(path, columns)] if path.exists() else []


def read(path: Path = NUMBERS) -> Mapping[str, Numbered]:
    return _numbers(path, read_bytes(path)) if path.exists() else {}


def read_pieces(path: Path = PIECES) -> dict[str, dict[str, str]]:
    return {r["number"]: r for r in _rows(path, PIECE_COLUMNS)}


def beside(data: Path) -> Path:
    """The numbers the files of a data or schematic folder go with: its own copy's, else the repo's."""
    own = (data / "schematic" / NUMBERS.name, data / NUMBERS.name)
    return next((p for p in own if p.is_file()), NUMBERS)


def device_id(numbered: Numbered, layer: str, role: str, position: str) -> str:
    """The ID now of one device of a number: the switch, block or mast itself, or a feedback, alias, detector or head
    of it. ValueError when it has no such device."""
    switch = numbered.id.removeprefix("switch:")
    if layer == "fb":
        return device_ids.fb_id(switch, position)
    if role == "lcc_alias":
        return device_ids.dcc_id(switch)
    if layer == "occupancy":
        return device_ids.det_id(numbered.id)
    if layer == "head":
        return device_ids.head_id(numbered.id, position)
    return numbered.id


def device_of(device_id: str) -> str:
    """The switch, block or mast an ID belongs to: a feedback's or alias's switch, a detector's block, a head's mast."""
    plain = re.sub(r"^(?:fb|dcc|switch):(\d+).*", r"switch:\1", device_id.removeprefix("det:"))
    return re.sub(r":(?:top|bottom|single)$", "", plain) if plain.startswith("mast:") else plain


def number_of(ident: str, numbers: Mapping[str, str]) -> tuple[str, str]:
    """(number, position) of a device by its ID, device_id the other way; `numbers`: {the ID of a number: the number}.
    ("", "") for an ID that belongs to none."""
    number = numbers.get(device_of(ident), "")
    tail = ident.rsplit(":", 1)[-1]
    return number, tail if number and (ident.startswith("fb:") or tail in device_ids.HEAD_PLACES) else ""


def id_now(row: Mapping[str, str], numbers: Mapping[str, Numbered], layer: str, role: str, name: str) -> str:
    """The ID now of the device a hand file's row gives by number and position; the row's own with no number. The one
    join of a hand file to the devices. FactsError, naming the row `name`, when they name no device of the plan."""
    number = row.get("number")
    if not number:
        return row["id"]
    if number not in numbers:
        raise FactsError(f"{name}: {number} is not in {NUMBERS.name}")
    try:
        now = device_id(numbers[number], layer, role, row.get("position") or "")
    except ValueError as exc:
        raise FactsError(f"{name} ({number}, {layer}): {exc}") from exc
    if gone := numbers[number].retired:
        raise FactsError(
            f"{name} ({layer}): {number} was retired in plan {gone}; "
            "remove the row, or give it the number of the device it is about now"
        )
    return now


def with_ids(rows: Iterable[Mapping[str, str]], numbers: Mapping[str, Numbered]) -> list[Mapping[str, str]]:
    """The rows of devices_field.csv, each that gives a number filled (filled) and with the ID its device has now
    (id_now)."""
    out: list[Mapping[str, str]] = []
    for r in rows:
        if not r.get("number"):
            out.append(r)
            continue
        name = r["user_name"] or r["layer"]
        ident = id_now(r, numbers, r["layer"], r["role"], name)
        out.append({**_filled_cells(r, numbers, name), "number": r["number"], "id": ident})
    return out


def filled(text: str, numbers: Mapping[str, Numbered], where: str) -> str:
    """`text` with what each permanent number in it is now: the switch number (N0027 is 5), its signal lever in a
    mast's or head's name (Mast N0027LA is Mast 6LA, ADR-024), or the block's or mast's ID. The text around it is kept
    (N0023A-N0048A is 1A-23A). FactsError as id_now, naming `where`."""

    def now(found: re.Match[str]) -> str:
        ident = id_now({"number": found[0]}, numbers, "", "", where)
        if not ident.startswith("switch:"):
            return ident
        switch = ident.split(":")[1]
        return str(int(switch) + 1) if text[: found.start()].endswith(("Mast ", "Head ")) else switch

    return NUMBER.sub(now, text)


def _filled_cells(row: Mapping[str, str], numbers: Mapping[str, Numbered], where: str) -> dict[str, str]:
    return {c: filled(v, numbers, where) if isinstance(v, str) and c not in FREE_TEXT else v for c, v in row.items()}


def filled_rows(path: Path, rows: Iterable[tuple[int, Mapping[str, str]]]) -> list[tuple[int, dict[str, str]]]:
    """The (line, row) pairs of the hand file `path`, each cell but free text filled by the numbers beside it."""
    numbers = read(beside(path.parent))
    return [(line, _filled_cells(row, numbers, f"{path.name} line {line}")) for line, row in rows]


def csv_text(columns: Iterable[str], rows: Iterable[Mapping[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def text(rows: Mapping[str, Numbered]) -> str:
    return csv_text(Numbered._fields, (rows[n]._asdict() for n in sorted(rows)))


def pieces_text(rows: Mapping[str, Mapping[str, str]]) -> str:
    return csv_text(PIECE_COLUMNS, (rows[n] for n in sorted(rows)))
