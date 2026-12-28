"""An as-built level's inputs to the mast plan; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

import check_device_master
import strand_keys
from device_map_inputs import CPS, STAGING, STAGING_LEVEL, STATIONS
from device_map_level_keys import staging_keys
from device_map_mast_records import MissingLengths, RuleError, SolvedSheet, StagingLayer
from device_map_schematic import builder, staging_layer
from hartlib.core import paths
from hartlib.layout import block_lengths, device_ids, devices, drawing_keys, railroad
from plan_bands import Band

MASTER = paths.rel(check_device_master.DEVICE_MAP)


class MastInputs(NamedTuple):
    layer: StagingLayer
    cp_of: Mapping[str, str]  # {switch: its desk area}
    locks: Mapping[str, str]  # {switch: its interlocking}
    no_train: frozenset[frozenset[str]]


def staging_mast_inputs(sheet: SolvedSheet, rows: Sequence[Mapping[str, str]]) -> MastInputs:
    """What device_map_mast_place's plan, generate and virtual_masts read of staging: the solved drawing's blocks
    under the names `rows` (the master's rows as the builder writes them) give their IDs, and their plan lengths."""
    areas = railroad.read_desk_areas(STATIONS)
    cp_of = {s: a.name for a in areas if a.level == STAGING for s in a.switches}
    interlockings = railroad.read_interlockings(CPS)
    check_level_rows(rows, interlockings)
    mine = [i for i in interlockings if i.level == STAGING]
    lay, bi, _found = staging_layer(*sheet)
    band = sheet.bands[bi][1]
    trials, ids = staging_keys(band, lay, bi)
    keys = drawn_rows(rows, band, trials, ids)
    names = {name: keys.rows[(STAGING_LEVEL, ident)]["user_name"] for name, ident in ids.items()}
    blocks = {sid: [names[b] for b in held] for sid, held in lay.rows[bi].items()}
    layer = StagingLayer(
        band=band,
        names={"os": {n: names[b] for n, b in lay.bands[bi]["os"].items()}, "blocks": blocks},
        cm=plan_cm(keys, blocks),
        parts=keys.parts(),
        stored=strand_keys.staging_names(band, builder().OVERRIDES.parent),
    )
    return MastInputs(layer, cp_of, switch_locks(mine, cp_of), railroad.no_train_pairs(mine))


def check_level_rows(rows: Sequence[Mapping[str, str]], interlockings: list[railroad.Interlocking]) -> None:
    """The rules every level's rows keep, on staging's as they are about to be written."""
    lines = [
        (n, dict(r))
        for n, r in enumerate(rows, 2)
        if r["level"] == STAGING_LEVEL and r["role"] not in devices.OUT_OF_MAPS
    ]
    cps = check_device_master.control_points(interlockings, STATIONS)
    places = check_device_master.known_places(interlockings, STATIONS)
    bad = check_device_master.row_problems(lines, cps, MASTER, check_device_master.CpRules({}, places))
    if bad:
        raise RuleError("; ".join(bad))


def drawn_rows(
    rows: Sequence[Mapping[str, str]], band: Band, trials: Mapping[str, str], ids: Mapping[str, str]
) -> drawing_keys.Keys:
    """Staging's turnout and block rows by drawing key; RuleError unless they are the drawing's, each key on the row
    of its own device ID."""
    try:
        keys = drawing_keys.read((STAGING_LEVEL,), rows=rows)
    except drawing_keys.DrawingKeyError as exc:
        raise RuleError(f"{MASTER}: {exc}") from exc
    drawn = {key: ids[name] for name, cell in trials.items() for key in drawing_keys.keys_of({"trial_name": cell})}
    turnouts, _os, _refs = strand_keys.placeholders(band)
    drawn |= {key: device_ids.switch_id(key.removeprefix("Switch ")) for key in turnouts.values()}
    held = {key: ident for key, (_level, ident) in keys.ids.items()}
    bad = [
        f"{key} is {drawn.get(key, 'nothing')} on the staging drawing and {held.get(key, 'no row')} here"
        for key in sorted(drawn.keys() | held.keys(), key=railroad.natural)
        if drawn.get(key) != held.get(key)
    ]
    for key, at in keys.ids.items():
        layer, want = keys.rows[at]["layer"], "turnout" if at[1].startswith("switch:") else "block"
        if layer != want:
            bad.append(f"{key} is on a {layer} row ({at[1]}), not a {want} row")
    if bad:
        raise RuleError(f"{MASTER}: trial names: " + "; ".join(bad))
    return keys


def plan_cm(keys: drawing_keys.Keys, blocks: Mapping[str, Sequence[str]]) -> dict[str, float]:
    """{block: its plan length in cm}; MissingLengths when a block of `blocks` ({strand: its blocks}) has none."""
    lengths = {
        p.id: p.plan_in * 2.54 for p in block_lengths.read_plan(block_lengths.PLAN).values() if p.level == STAGING_LEVEL
    }
    cm = {r["user_name"]: lengths[r["id"]] for r in keys.rows.values() if r["layer"] == "block" and r["id"] in lengths}
    missing = sorted({b for held in blocks.values() for b in held} - set(cm))
    if missing:
        raise MissingLengths(
            f"{block_lengths.PLAN_NAME} has no plan length for {missing}: the masts are not placed again "
            "until it does (python3 jmri/build/schematic/plan_lengths.py)"
        )
    return cm


def switch_locks(interlockings: Sequence[railroad.Interlocking], cp_of: Mapping[str, str]) -> dict[str, str]:
    """{switch: its interlocking}; RuleError on a switch no desk area has."""
    bad = [f"{i.name}: switch {s} is no staging switch" for i in interlockings for s in i.switches if s not in cp_of]
    if bad:
        raise RuleError(f"{CPS.name}: " + "; ".join(bad))
    return {s: i.name for i in interlockings for s in i.switches}
