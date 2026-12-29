"""The permanent number of every switch, mast and block (ADR-033, amendment of 2026-12-29), and the plan facts a switch
is recognised by in a new AnyRail plan.

    permanent_numbers.read()         # permanent_numbers.csv: {number: Numbered}, the retired ones too
    permanent_numbers.read_pieces()  # switch_pieces.csv: {number: its row}

Both are written by jmri/build/schematic/build_permanent_numbers.py alone; their sidecars describe the columns."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

from . import paths
from .railroad_facts import read_rows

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
