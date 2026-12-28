"""An as-built level's block and part rows; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import NamedTuple

import block_layer
from block_override_rows import OVERRIDES_NAME
from device_map_inputs import (
    PINS,
    STAGING,
    STATIONS,
    Places,
    StagingPin,
    helix_pins,
    read_places,
    read_staging_pins,
    staging_cps,
)
from device_map_level_keys import end_switches, helix_ends, line_cp, part_row, staging_keys
from device_map_master import master_rows
from device_map_plant import CORNER
from device_map_records import MasterCells
from device_map_rows import Device, Wired, check_unique, device_row, owner_over
from device_map_schematic import builder, helix_tracks, line_role
from device_map_staging import StagingSources, staging_layer
from device_map_staging_beans import Beans, NameMemory, check_numbers_kept, part_bean_names, staging_part_names
from hartlib.layout import device_ids, devices, layer_files, railroad
from map_error import MapError
from plan_bands import Bands
from plan_tracks import Joined, Runs

natural = railroad.natural
OCCUPANCY = re.compile(r"occupancy .*$")


class AsBuiltBlocks(NamedTuple):
    level: int
    lay: block_layer.Layer
    blocks: set[str]  # the OS blocks and track blocks, not the parts
    trials: Mapping[str, str]
    ids: Mapping[str, str]
    cp_of: Mapping[str, str]
    field: Mapping[tuple[str, ...], Mapping[str, str]]  # devices.field_index
    wired: Mapping[str, StagingPin]  # {block ID: its detector}
    places: Places
    helix: Mapping[str, set[str]]  # helix_ends
    numbers: NameMemory
    bad: list[str]  # the problems found, filled in place

    def owner(self, ident: str) -> Mapping[str, str]:
        return self.field.get((str(self.level), ident), {})

    def owner_name(self, name: str) -> str:
        return self.owner(self.ids.get(name, "")).get("user_name") or name


def staging_block_rows(
    bands: Bands, joined: Joined, runs: Runs, files: devices.Files, sources: StagingSources = StagingSources()
) -> list[MasterCells]:
    """Staging's block and part rows as generated, for owned_rows: its drawn blocks on wiring.csv's detectors."""
    lay, bi, _found = staging_layer(bands, joined, runs, sources.exceptions)
    trials, ids = staging_keys(bands[bi][1], lay, bi)
    helix = helix_tracks()
    helix_map = layer_files.read("plan_overrides", "main_upper", builder().OVERRIDES.parent).get("helix", {})
    pins = read_staging_pins(sources.pins, files=files)
    on_helix = helix_pins(sources.pins, helix_map)
    given = AsBuiltBlocks(
        level=STAGING,
        lay=lay,
        blocks=set(lay.bands[bi]["os"].values()) | set(lay.tracks),
        trials=trials,
        ids=ids,
        cp_of=staging_cps(),
        field=devices.field_index(files),
        wired={i: StagingPin(0, "", node, k, i) for i, (node, k) in on_helix.items()} | {p.id: p for p in pins if p.id},
        places=read_places() if sources.places is None else sources.places,
        helix=helix_ends(helix),
        numbers=staging_part_names(files) if sources.part_names is None else sources.part_names,
        bad=[],
    )
    check_pins(given, pins)
    rows = as_built_block_rows(given)
    check_numbers_kept([owner_over(r, given.owner(r["id"]) or None) for r in rows], given.numbers)
    return rows


def as_built_block_rows(given: AsBuiltBlocks) -> list[MasterCells]:
    """The block and part rows of `given` in name order. MapError naming every problem found."""
    beans = as_built_beans(given)
    check_drawn(given)
    named = {n: as_built_block(given, n, beans) for n in given.blocks if n in given.ids}
    for name in sorted(given.lay.parts, key=natural):
        if name in given.ids:
            named[name] = as_built_part(given, name, beans[name], named.get(given.lay.parts[name]["part_of"]))
    if given.bad:
        raise MapError("; ".join(given.bad))
    rows = [named[n] for n in sorted(named, key=natural)]
    check_unique(rows, "staging's block rows")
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
                f"{devices.FIELD_FILE}: staging block {given.owner_name(n)} (id {given.ids[n]}): it gives {has} but "
                f"not {lacks}; give both, or neither for the builder's numbers"
            )
        elif not jmri:
            numbered.append(n)
    mine, taken = given.numbers
    try:
        return part_bean_names(numbered, {n: mine[given.ids[n]] for n in numbered if given.ids.get(n) in mine}, taken)
    except MapError as exc:
        raise MapError(f"staging parts: {exc}") from exc


def as_built_block(given: AsBuiltBlocks, name: str, beans: Mapping[str, Beans]) -> MasterCells:
    ident = given.ids[name]
    held = given.owner(ident).get("role")
    if ident.startswith("os:"):
        role = CORNER if ":A-" in ident else "os"
        cp = given.cp_of.get(ident.split(":")[1], "")
        if held and held not in devices.OS_ROLES:
            given.bad.append(
                f"{devices.FIELD_FILE}: staging block {given.owner_name(name)} (id {ident}): its role is one of "
                f"{', '.join(devices.OS_ROLES)}, not {held!r}"
            )
    else:
        track, half = given.lay.tracks[name]
        role, cp = line_role(track, half), ""
        if (held or role) in devices.LINE_ROLES:
            cp = line_cp(name, given.level, track, given.places, given.helix)
            check_ruled(given, name, "cp", cp)
    pin = given.wired.get(ident)
    if pin:
        check_ruled(given, name, "node", str(pin.node))
    block = Device(given.level, cp, "block", name, role, ident, trial=given.trials[name])
    row = master_rows([device_row(block, Wired("", pin.node if pin else "", ""))])[0]
    return numbered_row(dict(row, jmri_comment=block_comment(given, name, pin)), beans.get(name))


def numbered_row(row: MasterCells, beans: Beans | None) -> MasterCells:
    if beans is None:
        return row
    out = dict(row, assignment="virtual", jmri_name=beans.jmri_name, layout_block=beans.layout_block)
    out["description"] = devices.describe(out)
    return out


def block_comment(given: AsBuiltBlocks, name: str, pin: StagingPin | None) -> str:
    """The owner's words, else the block's name, with its detector where devices.OCCUPANCY_MARK stands."""
    words = given.owner(given.ids[name]).get("jmri_comment", "")
    marked = devices.OCCUPANCY_MARK in words
    said = f"{devices.FIELD_FILE}: staging block {given.owner_name(name)}: its jmri_comment"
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
        given.bad.append(f"staging part {name}: its block {part['part_of']} has no row to take its detector from")
        return row
    detector = OCCUPANCY.search(block["jmri_comment"])
    if detector is None:
        given.bad.append(f"staging part {name}: its block {of} has no occupancy in its comment")
        return row
    ends = " to ".join(f"Switch {sw}" for sw in end_switches(part["track"]))
    row["jmri_comment"] = f"Part of {of}, the track from {ends}; {detector.group(0)}"
    return row


def check_ruled(given: AsBuiltBlocks, name: str, column: str, value: str) -> None:
    held = given.owner(given.ids[name]).get(column)
    if held and held != value:
        given.bad.append(
            f"{devices.FIELD_FILE}: staging block {given.owner_name(name)} (id {given.ids[name]}): its {column} is "
            f"the builder's, {value!r}, not {held!r}; clear the cell"
        )


def check_drawn(given: AsBuiltBlocks) -> None:
    """The owner's rows and stations.csv name only blocks the level draws, and no part has a row of the owner's."""
    drawn = given.blocks | set(given.lay.parts)
    no_id = {n for n in drawn if n not in given.ids}
    given.bad.extend(
        f"staging block {n}: the plan gives it no ends, so no device ID" for n in sorted(no_id, key=natural)
    )
    for name in sorted(given.lay.parts.keys() & given.ids.keys(), key=natural):
        ident = given.ids[name]
        held = [r for i in (ident, device_ids.det_id(ident)) if (r := given.owner(i))]
        if held:
            given.bad.append(
                f"staging block {name} is now part of {given.lay.parts[name]['part_of']} ({OVERRIDES_NAME}), but "
                f"{devices.FIELD_FILE} still has its "
                + " and ".join(f"{r['layer']} row {r['user_name']}" for r in held)
                + ": remove them (its detector's input becomes a spare)"
            )
    known = {given.ids[n] for n in drawn - no_id}
    stray = [
        f"block {r['user_name'] or '(no name)'} (id {r['id']})"
        for (level, ident), r in sorted(given.field.items())
        if level == str(given.level) and r["layer"] == "block" and ident not in known and r["user_name"] not in no_id
    ]
    if stray:
        given.bad.append(f"staging rows of {devices.FIELD_FILE} the drawing has no block for: " + ", ".join(stray))
    given.bad.extend(
        f"{STATIONS.name}: {', '.join(given.places.tracks[t])} lists {t.removeprefix('Track ')} in its tracks, "
        "which is no staging block"
        for t in sorted(given.places.tracks)
        if t not in drawn
    )


def check_pins(given: AsBuiltBlocks, pins: Iterable[StagingPin]) -> None:
    """Each detector of `pins` is on a block the level draws and no helix block, whose detector is the other level's."""
    helix = {given.ids[n] for n in given.helix if n in given.ids}
    drawn = {given.ids[n] for n in given.blocks | set(given.lay.parts) if n in given.ids}
    for p in pins:
        if p.id in helix:
            given.bad.append(
                f"{PINS.name} line {p.line}: {p.block} is a helix block; its detector is its main or upper row's"
            )
        elif p.id and p.id not in drawn:
            given.bad.append(f"{PINS.name} line {p.line}: staging has no block {p.block} ({p.id})")
