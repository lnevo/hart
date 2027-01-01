"""Which way HART's switches face: plan_overrides.json's direction_breaks, read for the schematic plugin's rule
(schematic.direction_breaks) over the plan's graphs: wiki/pipelines/schematic-panels.md."""

from __future__ import annotations

import functools
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import plan_bands
import publish_draft as pd
from hartlib.core.files import read_bytes
from hartlib.layout import layer_files, track_names
from map_error import MapError
from schematic import direction_breaks
from schematic import sheet as sheets
from schematic.direction_breaks import Break, Graph, Rail
from schematic.plan_tracks import Bands, Levels

KEY = "direction_breaks"


def _folder(data: Path | None) -> Path:
    """`data`, or publish_draft.DATA as it is when called (a default bound at import keeps the folder of the first
    import, which is a patched one in a test)."""
    return Path(pd.DATA if data is None else data)


def _where(sheet: str) -> str:
    return f"plan_overrides.json[{sheet}] {KEY}"


def read(sheet: str, data: Path | None = None) -> list[Break]:
    runs = layer_files.read("plan_overrides", sheet, _folder(data)).get(KEY)
    if not isinstance(runs, list) or not all(isinstance(r, str) and "-" in r for r in runs):
        raise MapError(
            f'{_where(sheet)} must be a list of runs ("1C-5A"), not {runs!r}: each sheet lists '
            "where direction turns back"
        )
    breaks = [(a, b) for a, b in (r.split("-", 1) for r in runs)]
    if len({track_names.run_of(a, b) for a, b in breaks}) != len(breaks):
        raise MapError(f"{_where(sheet)} lists a run twice: {runs}")
    return breaks


def solve(sheet: str, g: Graph, opts: Mapping[str, Any], data: Path | None = None) -> Rail:
    return direction_breaks.solve(g, opts, read(sheet, data), _where(sheet))


def prepared(data: Path | None = None) -> dict[str, tuple[Graph, dict]]:
    return _prepared(_folder(data))


@functools.cache
def _prepared(data: Path) -> dict[str, tuple[Graph, dict]]:
    # why: sheet.solve's steps before any layout (node ids are the bands'); layer 1 only, as preferences only draw
    inputs = [(str(pd.GRAPHS / g), n) for g, n in pd.INPUTS]
    plan = layer_files.merged(data)
    optlist = [dict(sheets.DEFAULTS, **{k: v for k, v in plan[n].items() if not k.startswith("_")}) for _g, n in inputs]
    declared = [v for o in optlist for v in o.get("helix", {}).values()]
    tracks = sheets.helix_order(declared, optlist[-1])
    return {name: (sheets.prepare(json.loads(read_bytes(g)), o, tracks), o) for (g, name), o in zip(inputs, optlist)}


def facts(sheet: str, data: Path | None = None) -> Rail:
    return _facts(sheet, _folder(data))


@functools.cache
def _facts(sheet: str, data: Path) -> Rail:
    got = _prepared(data)
    if sheet not in got:
        raise MapError(f"no plan input for sheet {sheet!r} (inputs: {', '.join(got)})")
    return solve(sheet, *got[sheet], data)


def sheet_of(title: str, data: Path | None = None) -> str:
    for sheet in track_names.PLAN_GRAPHS:
        if title in plan_bands.band_levels(layer_files.read("plan_overrides", sheet, _folder(data))):
            return sheet
    raise MapError(f"no sheet of plan_overrides.json draws band {title!r}")


def band_rails(bands: Bands, levels: Levels, data: Path | None = None) -> dict[int, Rail]:
    return {
        bi: direction_breaks.band_rail(title, band, facts(sheet_of(title, data), data))
        for bi, (title, band, _o) in enumerate(bands)
        if title in levels
    }
