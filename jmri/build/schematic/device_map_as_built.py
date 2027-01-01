"""An as-built level's block, part and detector rows; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

import block_layer
from block_override_rows import OVERRIDES_NAME
from device_map_inputs import (
    PINS,
    LOWER,
    STATIONS,
    Places,
    LowerLevelPin,
    helix_pins,
    read_places,
    read_lower_level_pins,
    lower_level_cps,
)
from device_map_level_keys import end_switches, helix_ends, line_cp, part_row, lower_level_keys
from device_map_master import (
    Beans,
    NameMemory,
    check_numbers_kept,
    master_rows,
    part_bean_names,
    lower_level_part_names,
)
from device_map_plant import CORNER
from device_map_records import MasterCells
from device_map_rows import Device, Wired, check_unique, device_row, owner_over
from device_map_schematic import builder, helix_tracks, line_role, lower_level_layer
from hartlib.layout import device_ids, devices, layer_files, level_devices, railroad
from map_error import MapError
from block_layer import Runs
from schematic.plan_tracks import Bands, Joined

natural = railroad.natural
OCCUPANCY = re.compile(r"occupancy .*$")


class LowerLevelSources(NamedTuple):
    exceptions: Path | None = None
    pins: Path | None = None
    places: Places | None = None
    part_names: NameMemory | None = None


class AsBuiltBlocks(NamedTuple):
    level: int
    lay: block_layer.Layer
    blocks: set[str]  # the OS blocks and track blocks, not the parts
    trials: Mapping[str, str]
    ids: Mapping[str, str]
    cp_of: Mapping[str, str]
    field: Mapping[tuple[str, ...], Mapping[str, str]]  # devices.field_index
    pins: Sequence[LowerLevelPin]  # the level's own detectors, the spare inputs too
    wired: Mapping[str, LowerLevelPin]  # {block ID: its detector}, a helix block's from its other level
    places: Places
    helix: Mapping[str, set[str]]  # helix_ends
    numbers: NameMemory
    bad: list[str]  # the problems found, filled in place

    def owner(self, ident: str) -> Mapping[str, str]:
        return self.field.get((str(self.level), ident), {})

    def owner_name(self, name: str) -> str:
        return self.owner(self.ids.get(name, "")).get("user_name") or name

    def owned(self, row: MasterCells) -> MasterCells:
        return owner_over(row, self.owner(row["id"]) or None)


def lower_level_generated_rows(
    bands: Bands, joined: Joined, runs: Runs, files: devices.Files, sources: LowerLevelSources = LowerLevelSources()
) -> list[MasterCells]:
    """The lower level's block, part, occupancy and spare rows as generated, for owned_rows: its drawn blocks on
    wiring.csv's detectors."""
    lay, bi, _found = lower_level_layer(bands, joined, runs, sources.exceptions)
    trials, ids = lower_level_keys(bands[bi][1], lay, bi)
    helix = helix_tracks()
    helix_map = layer_files.read("plan_overrides", "main_upper", builder().OVERRIDES.parent).get("helix", {})
    pins = read_lower_level_pins(sources.pins, files=files)
    on_helix = helix_pins(sources.pins, helix_map)
    given = AsBuiltBlocks(
        level=LOWER,
        lay=lay,
        blocks=set(lay.bands[bi]["os"].values()) | set(lay.tracks),
        trials=trials,
        ids=ids,
        cp_of=lower_level_cps(),
        field=devices.field_index(files),
        pins=pins,
        wired={i: LowerLevelPin(0, "", node, k, i) for i, (node, k) in on_helix.items()}
        | {p.id: p for p in pins if p.id},
        places=read_places() if sources.places is None else sources.places,
        helix=helix_ends(helix),
        numbers=lower_level_part_names(files) if sources.part_names is None else sources.part_names,
        bad=[],
    )
    rows = as_built_level_rows(given)
    check_numbers_kept([given.owned(r) for r in rows], given.numbers)
    return rows


def as_built_level_rows(given: AsBuiltBlocks) -> list[MasterCells]:
    """The block and part rows of `given` in name order, then its occupancy and spare rows in the order of the names
    the owner gives them. MapError naming every problem found."""
    check_pins(given)
    beans = as_built_beans(given)
    check_drawn(given)
    named = {n: as_built_block(given, n, beans) for n in given.blocks if n in given.ids}
    for name in sorted(given.lay.parts, key=natural):
        if name in given.ids:
            named[name] = as_built_part(given, name, beans[name], named.get(given.lay.parts[name]["part_of"]))
    detectors = [*as_built_detectors(given, named), *as_built_spares(given)]
    check_field_rows(given)
    if given.bad:
        raise MapError("; ".join(given.bad))
    rows = [named[n] for n in sorted(named, key=natural)]
    rows += sorted(detectors, key=lambda r: natural(given.owned(r)["user_name"]))
    check_unique(rows, "the lower level's block and occupancy rows")
    return rows


def as_built_beans(given: AsBuiltBlocks) -> dict[str, Beans]:
    """{part, or block the owner gives no bean names: its numbers} (part_bean_names)."""
    numbered = list(given.lay.parts)
    for n in sorted(given.blocks & given.ids.keys(), key=natural):
        own = given.owner(given.ids[n])
        jmri, layout = own.get("jmri_name"), own.get("layout_block")
        if bool(jmri) != bool(layout):
            has, lacks = ("jmri_name", "layout_block") if jmri else ("layout_block", "jmri_name")
            given.bad.append(
                f"{devices.FIELD_FILE}: lower level block {given.owner_name(n)} (id {given.ids[n]}): "
                f"it gives {has} but not {lacks}; give both, or neither for the builder's numbers"
            )
        elif not jmri:
            numbered.append(n)
    mine, taken = given.numbers
    try:
        return part_bean_names(numbered, {n: mine[given.ids[n]] for n in numbered if given.ids.get(n) in mine}, taken)
    except MapError as exc:
        raise MapError(f"lower level parts: {exc}") from exc


def as_built_block(given: AsBuiltBlocks, name: str, beans: Mapping[str, Beans]) -> MasterCells:
    ident = given.ids[name]
    held = given.owner(ident).get("role")
    if ident.startswith("os:"):
        role = CORNER if ":A-" in ident else "os"
        cp = given.cp_of.get(ident.split(":")[1], "")
        if held in devices.LINE_ROLES:
            given.bad.append(
                f"{devices.FIELD_FILE}: lower level block {given.owner_name(name)} (id {ident}): "
                f"an OS block cannot take the line role {held!r}"
            )
    else:
        track, half = given.lay.tracks[name]
        role, cp = line_role(track, half), ""
        if (held or role) in devices.LINE_ROLES:
            cp = line_cp(name, given.level, track, given.places, given.helix)
            check_ruled(given, ident, f"block {given.owner_name(name)}", cp=cp)
    pin = given.wired.get(ident)
    if pin:
        check_ruled(given, ident, f"block {given.owner_name(name)}", node=str(pin.node))
    block = Device(given.level, cp, "block", name, role, ident, trial=given.trials[name])
    row = master_rows([device_row(block, Wired("", pin.node if pin else "", ""))])[0]
    return numbered_row(dict(row, jmri_comment=block_comment(given, name, pin)), beans.get(name))


def numbered_row(row: MasterCells, beans: Beans | None) -> MasterCells:
    if beans is None:
        return row
    out = dict(row, assignment="virtual", jmri_name=beans.jmri_name, layout_block=beans.layout_block)
    out["description"] = devices.describe(out)
    return out


def block_comment(given: AsBuiltBlocks, name: str, pin: LowerLevelPin | None) -> str:
    """The owner's words, else the block's name, with its detector where devices.OCCUPANCY_MARK stands."""
    words = given.owner(given.ids[name]).get("jmri_comment", "")
    marked = devices.OCCUPANCY_MARK in words
    said = f"{devices.FIELD_FILE}: lower level block {given.owner_name(name)}: its jmri_comment"
    if pin is None:
        if marked:
            given.bad.append(f"{said} marks {devices.OCCUPANCY_MARK}, but no {PINS.name} pin wires it")
        return words or name
    detector = f"occupancy {pin.input} / {pin.sensor}"
    if words and not marked:
        given.bad.append(f'{said} {words!r} has no {devices.OCCUPANCY_MARK} for its detector\'s "{detector}"')
    return devices.fill_occupancy(words or f"{name}; {devices.OCCUPANCY_MARK}", detector)


def as_built_part(given: AsBuiltBlocks, name: str, beans: Beans, block: MasterCells | None) -> MasterCells:
    """A part's row, its words naming its block as the owner does; follow_renames gives part_of that name."""
    part = given.lay.parts[name]
    of = given.owner_name(part["part_of"])
    named = part_row(str(given.level), name, {**part, "part_of": of}, given.trials[name], given.ids[name])
    row = dict(numbered_row(named, beans), part_of=part["part_of"])
    row["cp"] = line_cp(name, given.level, part["track"], given.places, given.helix)
    if block is None:
        given.bad.append(f"lower level part {name}: its block {part['part_of']} has no row to take its detector from")
        return row
    detector = OCCUPANCY.search(block["jmri_comment"])
    if detector is None:
        given.bad.append(f"lower level part {name}: its block {of} has no occupancy in its comment")
        return row
    ends = " to ".join(f"Switch {sw}" for sw in end_switches(part["track"]))
    row["jmri_comment"] = f"Part of {of}, the track from {ends}; {detector.group(0)}"
    return row


def as_built_detectors(given: AsBuiltBlocks, named: Mapping[str, MasterCells]) -> list[MasterCells]:
    """The occupancy row of each block but a helix block, whose detector is the other level's: its place, role and
    words the block's as the owner has them, its blocks cell the drawn name, for follow_renames."""
    wired = {p.id: p for p in given.pins if p.id}
    rows = []
    for name in sorted((given.blocks & given.ids.keys()) - set(given.helix), key=natural):
        ident = device_ids.det_id(given.ids[name])
        pin = wired.get(given.ids[name])
        if pin is None:
            detector = given.owner(ident).get("user_name") or level_devices.occupancy_user(name)
            given.bad.append(f"lower level block {name}: its detector {detector} has no level 1 row in {PINS.name}")
            continue
        block = given.owned(named[name])
        of = block["user_name"]
        user = level_devices.occupancy_user(of)
        device = Device(given.level, block["cp"], "occupancy", user, block["role"], ident, pin.sensor)
        wiring = Wired(pin.sensor, pin.node, pin.wiring)
        row = master_rows([device_row(device, wiring, f"blocks {of}", blocks=name, detector="wired")])[0]
        ruled = {c: row[c] for c in ("cp", "node", "system_name", "jmri_name")}
        check_ruled(given, ident, f"detector {given.owned(row)['user_name']}", **ruled)
        rows.append(row)
    return rows


def as_built_spares(given: AsBuiltBlocks) -> list[MasterCells]:
    """The row of each input with no block, or whose block is now a part."""
    parts = {given.ids[n] for n in given.lay.parts if n in given.ids}
    rows = []
    for p in given.pins:
        if not p.id or p.id in parts:
            ident = device_ids.spare_id(p.sensor)
            spare = Device(given.level, "", "occupancy", f"unused {p.input}", "spare", ident, p.sensor)
            row = master_rows([device_row(spare, Wired(p.sensor, p.node, p.wiring), detector="none")])[0]
            rows.append(dict(row, assignment="spare"))
    return rows


def check_ruled(given: AsBuiltBlocks, ident: str, what: str, **ruled: str) -> None:
    for column, value in ruled.items():
        held = given.owner(ident).get(column)
        if held and held != value:
            given.bad.append(
                f"{devices.FIELD_FILE}: lower level {what} (id {ident}): its {column} is the builder's, {value!r}, not "
                f"{held!r}; clear the cell"
            )


def check_field_rows(given: AsBuiltBlocks) -> None:
    """Each block and occupancy row of the owner's is a drawn block's or its detector's, and none is a spare input's."""
    drawn = given.blocks | set(given.lay.parts)
    no_id = {n for n in drawn if n not in given.ids}
    own_detector = drawn - set(given.helix) - no_id
    known = {
        "block": {given.ids[n] for n in drawn - no_id},
        "occupancy": {device_ids.det_id(given.ids[n]) for n in own_detector},
    }
    reported = {"block": no_id, "occupancy": {level_devices.occupancy_user(n) for n in no_id}}
    left = {
        (r["layer"], ident): r
        for (level, ident), r in given.field.items()
        if level == str(given.level)
        and r["layer"] in known
        and ident not in known[r["layer"]]
        and r["user_name"] not in reported[r["layer"]]
    }
    for p in given.pins:
        name, ident = f"unused {p.input}", device_ids.spare_id(p.sensor)
        for k in [k for k, r in left.items() if k[0] == "occupancy" and (k[1] == ident or r["user_name"] == name)]:
            del left[k]
            given.bad.append(
                f"{devices.FIELD_FILE}: occupancy {name} is a spare input of {PINS.name}, which makes its row: "
                "remove the field row"
            )
    if left:
        given.bad.append(
            f"lower level rows of {devices.FIELD_FILE} the drawing has no block for: "
            + ", ".join(
                f"{layer} {r['user_name'] or '(no name)'} (id {ident})" for (layer, ident), r in sorted(left.items())
            )
        )


def check_drawn(given: AsBuiltBlocks) -> None:
    """stations.csv names only blocks the level draws, each has an ID, and no part has a row of the owner's."""
    drawn = given.blocks | set(given.lay.parts)
    no_id = {n for n in drawn if n not in given.ids}
    given.bad.extend(
        f"lower level block {n}: the plan gives it no ends, so no device ID" for n in sorted(no_id, key=natural)
    )
    for name in sorted(given.lay.parts.keys() & given.ids.keys(), key=natural):
        ident = given.ids[name]
        held = [r for i in (ident, device_ids.det_id(ident)) if (r := given.owner(i))]
        if held:
            given.bad.append(
                f"lower level block {name} is now part of {given.lay.parts[name]['part_of']} ({OVERRIDES_NAME}), but "
                f"{devices.FIELD_FILE} still has its "
                + " and ".join(f"{r['layer']} row {r['user_name']}" for r in held)
                + ": remove them (its detector's input becomes a spare)"
            )
    given.bad.extend(
        f"{STATIONS.name}: {', '.join(given.places.tracks[t])} lists {t.removeprefix('Track ')} in its tracks, "
        "which is no lower level block"
        for t in sorted(given.places.tracks)
        if t not in drawn
    )


def check_pins(given: AsBuiltBlocks) -> None:
    """Each detector is on a block the level draws and no helix block, whose detector is the other level's."""
    helix = {given.ids[n] for n in given.helix if n in given.ids}
    drawn = {given.ids[n] for n in given.blocks | set(given.lay.parts) if n in given.ids}
    for p in given.pins:
        if p.id in helix:
            given.bad.append(
                f"{PINS.name} line {p.line}: {p.block} is a helix block; its detector is its main or upper row's"
            )
        elif p.id and p.id not in drawn:
            given.bad.append(f"{PINS.name} line {p.line}: the lower level has no block {p.block} ({p.id})")
