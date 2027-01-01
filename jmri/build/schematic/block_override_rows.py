"""block_overrides.csv for the schematic builders: its rows (hartlib.layout.hand_lists.read_block_overrides, the file's one
reader, which has the kinds and row shapes), the OS block names it gives, and the whole file as the schematic plugin's
Overrides (read_overrides), which finds the track or crossover half each row names. hartlib's HandListError comes out
as a MapError.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import publish_draft  # noqa: F401  first: it puts the plugin on the path
from hartlib.layout import hand_lists
from map_error import MapError
from schematic.block_overrides import HalfGift, MastRow, Overrides, Split, TrackGift

OVERRIDES_NAME = hand_lists.OVERRIDES_NAME  # in the schematic data folder, beside plan_overrides.json
OVERRIDE_COLUMNS = hand_lists.OVERRIDE_COLUMNS
OVERRIDE_KINDS = hand_lists.OVERRIDE_KINDS

OverrideRow = dict[str, Any]  # one checked row of block_overrides.csv, as hand_lists.read_block_overrides gives it


def read_block_overrides(path: Path, kinds: tuple[str, ...] = OVERRIDE_KINDS) -> list[OverrideRow]:
    """hartlib.layout.hand_lists.read_block_overrides (its text has the kinds and rows), its HandListError a MapError."""
    try:
        return hand_lists.read_block_overrides(path, kinds)
    except hand_lists.HandListError as exc:
        raise MapError(str(exc)) from exc


def os_block_name(
    level: str,
    ident: str,
    halves: Mapping[tuple[str, str, str], str],
    names: Mapping[tuple[str, str], str] | None = None,
) -> str:
    """hartlib.layout.hand_lists.os_block_name, its HandListError a MapError."""
    try:
        return hand_lists.os_block_name(level, ident, halves, names)
    except hand_lists.HandListError as exc:
        raise MapError(str(exc)) from exc


def read_overrides(path: Path) -> Overrides:
    """Every row of block_overrides.csv as the plugin's block and mast rules take them. A lower level crossover half is known by
    the switch its leg A track runs to, a main or upper one by its plan label ("119A")."""
    rows = read_block_overrides(path)
    return Overrides(
        path.name,
        tracks=[
            TrackGift(*_named(r), r["block"], _parallel(r), r["end"], r["cm"], r["inside"] == "yes")
            for r in rows
            if r["kind"] == "track"
        ],
        halves=[
            HalfGift(
                r["line"],
                int(r["level"]),
                r["switch_a"] if r["switch_b"] else f"{r['switch_a']}{r['half'].upper()}",
                r["block"],
                r["switch_b"],
            )
            for r in rows
            if r["kind"] == "crossover_half"
        ],
        splits=[Split(*_named(r), _parallel(r)) for r in rows if r["kind"] == "split"],
        running=[MastRow(*_named(r), _parallel(r)) for r in rows if r["kind"] == "running"],
    )


def _named(r: OverrideRow) -> tuple[int, int, tuple[str, str]]:
    return r["line"], int(r["level"]), (r["switch_a"], r["switch_b"])


def _parallel(r: OverrideRow) -> int | None:
    return int(r["parallel"]) if r["parallel"] else None
