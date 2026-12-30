"""The permanent number of every switch, mast and block (ADR-033, amendment of 2026-12-29), and the plan facts a switch
is recognised by in a new AnyRail plan.

    permanent_numbers.read()         # permanent_numbers.csv: {number: Numbered}, the retired ones too
    permanent_numbers.read_pieces()  # switch_pieces.csv: {number: its row}
    permanent_numbers.id_now(row, numbers, ...)  # the ID now of the device a hand file's row gives by number

Both are written by jmri/build/schematic/build_permanent_numbers.py alone; their sidecars describe the columns."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

from . import device_ids, paths
from .railroad_facts import FactsError, read_rows

NUMBERS = paths.LAYOUT_DATA / "schematic/permanent_numbers.csv"
PIECES = paths.LAYOUT_DATA / "schematic/switch_pieces.csv"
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


def _rows(path: Path, columns: Iterable[str]) -> list[dict[str, str]]:
    return [row for _line, row in read_rows(path, columns)] if path.exists() else []


def read(path: Path = NUMBERS) -> dict[str, Numbered]:
    return {r["number"]: Numbered(**r) for r in _rows(path, Numbered._fields)}


def read_pieces(path: Path = PIECES) -> dict[str, dict[str, str]]:
    return {r["number"]: r for r in _rows(path, PIECE_COLUMNS)}


def beside(data: Path) -> Path:
    """The numbers a data folder's devices_field.csv goes with: its own copy's, else the repo's."""
    own = data / "schematic" / NUMBERS.name
    return own if own.is_file() else NUMBERS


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
    """The rows of devices_field.csv, each with the ID its device has now (id_now)."""
    return [
        {**r, "id": id_now(r, numbers, r["layer"], r["role"], r["user_name"])} if r.get("number") else r for r in rows
    ]


def _text(columns: Iterable[str], rows: Iterable[Mapping[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def text(rows: Mapping[str, Numbered]) -> str:
    return _text(Numbered._fields, (rows[n]._asdict() for n in sorted(rows)))


def pieces_text(rows: Mapping[str, Mapping[str, str]]) -> str:
    return _text(PIECE_COLUMNS, (rows[n] for n in sorted(rows)))
