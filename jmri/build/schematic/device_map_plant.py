"""The main and upper plant rows of the device map: every switch's turnout, alias and feedback, every OS block, part
and track with its occupancy row, and the wiring each is planned on.

build_device_map.build() calls these stages in order over one MapBuild (device_map_records), which they fill in
place: switch_and_os_rows, part_rows, track_rows, then, once the masts are placed (device_map_level_masts),
check_frozen_cps and assign_ports. A device wiring.csv holds (frozen, or a pinned detector) keeps its own values;
every other one takes the next free place on a node of its level and area (device_map_nodes.Nodes).

Only mainline turnouts are wired (the owner's rule, docs/wiring/README.md): a switch with a leg on a main track (a
track whose strands carry the `main` flag of main_lines.csv's main route, plan_tracks.Track["main"];
mainline_switches), and a local switch switches.csv marks wired (the owner's exception; wired_switches). Every other
main and upper switch is thrown by hand: its turnout row and DCC twin stay (JMRI keeps the bean and the DCC address),
with no system name, node or pins, its notes starting level_devices.HAND_THROWN, and it has no feedback rows.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import mast_rule  # noqa: E402  LOOP_HALF
import block_override_rows  # noqa: E402
from device_map_inputs import PINS, UID, loop_placeholder  # noqa: E402
from device_map_level_keys import helix_ends, line_cp, part_row  # noqa: E402
from device_map_nodes import DetectorInput, Nodes  # noqa: E402
from device_map_records import DeviceMapRow, Group, MapBuild, MasterCells, cells  # noqa: E402
from device_map_rows import UNWIRED, Device, SwitchSpec, Wired, device_row, switch_device_rows  # noqa: E402
from device_map_schematic import half_blocks, line_role  # noqa: E402
from hartlib.layout import device_ids, devices, level_devices, names  # noqa: E402
from hartlib.layout import railroad  # noqa: E402
from map_error import MapError  # noqa: E402
from schematic.plan_tracks import Track  # noqa: E402

VIRTUAL_TURNOUT = level_devices.TURNOUT_PREFIX  # + switch number: the internal turnout the panels and desks use
occupancy_user = level_devices.occupancy_user
NOT_WIRED = "detector planned, not wired yet: no node or input"
NO_DETECTOR = "no detector planned: dark until decided"
CORNER = "xover_corner"  # a double crossover's corner block and its occupancy row
OFF_MAIN = "no detector: off the main line"
HAND_THROWN = level_devices.HAND_THROWN  # starts a hand-thrown switch's turnout notes (level_devices.hand_thrown)
DETECTOR_OF_NOTE = {NOT_WIRED: "not_wired", NO_DETECTOR: "none"}  # an occupancy row with no input: its detector fact
PART_OF_OS = re.compile(r"OS Switch (\d+)[a-d]?")
PIN_RE = re.compile(r"^Node: (\d+) (Turnout|Signal|Sensor|Block): (\d+)$")


def block_sensor(block: str) -> str:
    """The virtual occupancy sensor of a main or upper block (hartlib.layout.level_devices.block_sensor); MapError on a
    name that gives no clean key."""
    try:
        return level_devices.block_sensor(block)
    except ValueError as exc:
        raise MapError(str(exc)) from exc


def trial_of(st: MapBuild, name: str) -> str:
    """A block's trial name (level_keys); MapError when the block layer draws it on no strand."""
    if name not in st.trials:
        raise MapError(f"{name}: the block layer draws it on no strand, so it has no trial name")
    return st.trials[name]


def track_id(st: MapBuild, name: str) -> str:
    """A block's device ID, from the same plan ends as its trial name: no trial name, no ID (MapError)."""
    trial_of(st, name)
    return st.track_ids[name]


def add(st: MapBuild, device: Device, wired: Wired = UNWIRED, notes: str = "", **facts: str) -> None:
    """The device-map row of `device` (device_map_rows.device_row), with the role and device ID its caller gives
    from the plan facts it holds: no role is read off a name. A block row's ID is kept in st.block_ids for its
    detector and the masts facing it. MapError on a fact column that is not one."""
    # device_row gives every column of DeviceMapRow (its own check stops on any other)
    st.rows.append(cast(DeviceMapRow, device_row(device, wired, notes, **facts)))
    if device.layer == "block":
        st.block_ids[(str(device.level), device.user)] = device.ident


def occupancy(st: MapBuild, block: Device, wired: Wired = UNWIRED, notes: str = "") -> None:
    """The occupancy row of the block row `block`, whose level, cp and role it shares: its virtual sensor
    (jmri_name), the block it serves and its detector: planned on an input (`wired`, M2S), planned with no input yet
    (NOT_WIRED) or none planned (NO_DETECTOR). Its ID is its block's (det:<block id>): add the block row first."""
    detector = "planned" if wired.system else DETECTOR_OF_NOTE.get(notes)
    if detector is None:
        raise MapError(f"occupancy of {block.user}: no detector and no reason why ({notes!r})")
    jmri = block_sensor(block.user)
    ident = device_ids.det_id(st.block_ids[(str(block.level), block.user)])
    sensor = Device(block.level, block.cp, "occupancy", occupancy_user(block.user), block.role, ident, jmri)
    add(st, sensor, wired, notes, blocks=block.user, detector=detector)


def detected(st: MapBuild, block: Device, on: DetectorInput) -> None:
    """The occupancy row of the block row `block` with its detector planned on the input `on`."""
    node, k, packed = on
    occupancy(st, block, Wired(f"M2S{packed}", node, f"Node: {node} Block: {k + 1}"))


def mainline_switches(found: Iterable[Track]) -> set[str]:
    """The switch numbers at an end of a main track (Track["main"]): the switches with a leg on the main route,
    the only main and upper switches that are wired."""
    return {v for t in found if t["main"] for k, v in t["ends"] if k == "sw" and v is not None}


def wired_switches(st: MapBuild, cps: Sequence[railroad.Interlocking]) -> set[str]:
    """The main and upper switches that are wired: the mainline ones (mainline_switches) and the local switches
    switches.csv marks wired (the owner's exceptions). MapError, through check_wired, on what the rule refuses."""
    mainline = mainline_switches(st.found)
    exceptions = {s for s, r in st.loc.items() if r.wired}
    check_wired(st, cps, mainline, exceptions)
    return mainline | exceptions


def check_wired(st: MapBuild, cps: Sequence[railroad.Interlocking], mainline: set[str], exceptions: set[str]) -> None:
    """MapError on a control point switch with no leg on the main route (interlockings.csv holds only the
    interlockings that affect the main route), a local switch switches.csv marks wired that is mainline already (a
    redundant exception), or a hand-thrown switch with a turnout or feedback wiring.csv freezes or a detector it pins
    on its OS block."""
    off = sorted((s for cp in cps for s in cp.switches if s not in mainline), key=railroad.natural)
    if off:
        raise MapError(
            f"switch {', '.join(off)}: in a control point of interlockings.csv but no leg on the main "
            "route; a control point holds mainline switches only"
        )
    redundant = sorted(exceptions & mainline, key=railroad.natural)
    if redundant:
        raise MapError(
            f"switch {', '.join(redundant)}: switches.csv marks it wired, but it has a leg on the main "
            "route and is wired by the rule; leave its wired cell blank"
        )
    held: list[str] = []
    for s in sorted(set(st.loc) - mainline - exceptions, key=railroad.natural):
        held += [
            f"{k} {d}"
            for k, d in (("turnout", f"Switch {s}"), ("fb", f"FB Switch {s} N"), ("fb", f"FB Switch {s} R"))
            if (k, d) in st.nodes.frozen
        ]
        held += [f"detector {b}" for b in sorted(st.nodes.pins) if os_of(b) == s]
    if held:
        raise MapError(
            f"{PINS.name} holds {', '.join(held)} of a switch with no leg on the main route, which is "
            "hand-thrown (no wiring); take those rows out of wiring.csv, or mark the switch wired in "
            "switches.csv (the owner's exception)"
        )


def os_of(block: str) -> str | None:
    """The switch number of an OS block's name ("OS Switch 103", a half or corner "OS Switch 35b"), else None."""
    m = PART_OF_OS.fullmatch(block)
    return m.group(1) if m else None


def home_of(st: MapBuild, s: str) -> int:
    """The node of switch `s`'s turnout (st.home). MapError naming the switch when it has none: a hand-thrown switch
    (hand_thrown_rows) is on no node."""
    if s not in st.home:
        raise MapError(f"Switch {s} is hand-thrown and on no node, but a detector or track asks for its node")
    return st.home[s]


def switch_and_os_rows(st: MapBuild, cps: Sequence[railroad.Interlocking]) -> None:
    """Every switch's turnout, alias and feedback rows, control points first and then the local switches, then
    every switch's OS block rows: turnouts first, as a node's 12V boards come before its 5V boards. A local switch
    that is not wired (wired_switches) is hand-thrown: no node, pins or feedback (hand_thrown_rows)."""
    wired = wired_switches(st, cps)
    local = [(s, st.loc[s]) for s in sorted(st.loc, key=railroad.natural)]
    for cp in cps:
        listed = {s: st.nodes.switch_node(s, cp.area) for s in cp.switches}
        loose = [s for s in cp.switches if ("turnout", f"Switch {s}") not in st.nodes.frozen and listed[s] is None]
        node = st.nodes.pick(cp.level, cp.area, "turnout", len(loose)) if loose else None
        for s in cp.switches:
            switch_rows(st, Group(cp.level, cp.area, cp.name), s, listed[s] or node)
    for s, r in local:  # no control point: turnout and feedback, no signals or detection
        if s not in wired:
            hand_thrown_rows(st, Group(r.level, r.area, ""), s, f"{HAND_THROWN}; no control point: {r.notes}")
            continue
        node = st.nodes.switch_node(s, r.area) or (
            st.nodes.pick(r.level, r.area, "turnout") if ("turnout", f"Switch {s}") not in st.nodes.frozen else None
        )
        switch_rows(st, Group(r.level, r.area, ""), s, node, "no control point: " + r.notes)
    for cp in cps:
        for s in cp.switches:
            os_rows(st, Group(cp.level, cp.area, cp.name), s)
    for s, r in local:
        os_rows(st, Group(r.level, r.area, ""), s, detect=False)


def frozen_turnout(nodes: Nodes, device: str) -> Wired | None:
    w = nodes.take_frozen("turnout", device)
    return Wired(f"M2T{w.node * 100 + UID['turnout'] + w.index}", w.node, w.wiring_text) if w else None


def frozen_feedback(nodes: Nodes, device: str) -> Wired | None:
    w = nodes.take_frozen("fb", device)
    return Wired(w.address, w.node, w.wiring_text) if w else None


def turnout_wiring(st: MapBuild, s: str, node: int | None) -> Wired:
    """Where the turnout of switch `s` is wired: a frozen turnout's own wiring.csv values, else the next free
    turnout of `node`. MapError when it is not frozen and no node was picked for it."""
    frozen = frozen_turnout(st.nodes, f"Switch {s}")
    if frozen:
        return frozen
    if node is None:  # switch_and_os_rows picks a node for every control point with a switch not frozen
        raise MapError(f"Switch {s}: not frozen in {PINS.name}, and no node was picked for its turnout")
    k, packed = st.nodes.take(node, "turnout")
    return Wired(f"M2T{packed}", node, f"Node: {node} Turnout: {k}")


def feedback_wiring(st: MapBuild, group: Group, s: str, nr: str, turnout_node: object) -> Wired:
    """Where the feedback `nr` (N or R) of switch `s` is wired: a frozen one's own wiring.csv values, else the next
    free sensor input, on the turnout's node first."""
    frozen = frozen_feedback(st.nodes, f"FB Switch {s} {nr}")
    if frozen:
        return frozen
    node = st.nodes.pick(group.level, group.area, "sensor", prefer=[turnout_node])
    k, packed = st.nodes.take(node, "sensor")
    return Wired(f"M2S{packed}", node, f"Node: {node} Sensor: {k}")


def switch_rows(st: MapBuild, group: Group, s: str, node: int | None, note: str = "") -> None:
    """A switch's turnout, LCC alias and feedback rows (device_map_rows.switch_device_rows, the one maker, as
    the lower level's), wired by turnout_wiring and feedback_wiring. Main and upper bind the virtual turnout. Sets
    st.home and st.area_of for the switch."""
    turnout = turnout_wiring(st, s, node)
    st.home[s], st.area_of[s] = cast(int, turnout.node), (group.level, group.area)
    fbs = {nr: feedback_wiring(st, group, s, nr, turnout.node) for nr in "NR"}
    # switch_device_rows makes each row with device_row: every column of DeviceMapRow
    st.rows.extend(
        cast(
            list[DeviceMapRow],
            switch_device_rows(switch_spec(st, group, s, note), turnout, fbs),
        )
    )


def switch_spec(st: MapBuild, group: Group, s: str, note: str) -> SwitchSpec:
    alias_notes = "LCC alias of the MQTT turnout (ADR-005)"
    return SwitchSpec(
        level=group.level,
        cp=group.cp,
        number=s,
        labels=switch_labels(st, s),
        dcc=st.dcc[s],
        jmri=VIRTUAL_TURNOUT + s,
        notes=note,
        alias_notes=alias_notes,
    )


def switch_labels(st: MapBuild, s: str) -> list[str]:
    """The schematic labels of switch `s` on the main and upper bands ("127A", "127B")."""
    return [lb for labels in st.by_level.values() for lb in labels if railroad.switch_number(lb) == s]


class AsBuilt(NamedTuple):
    level: int
    labels: Mapping[str, Sequence[str]]  # {switch: its plan labels}
    cp_of: Mapping[str, str]
    field: Mapping[tuple[str, ...], Mapping[str, str]]  # devices.field_index


def as_built_switch_rows(nodes: Nodes, given: AsBuilt) -> list[DeviceMapRow]:
    """The turnout, LCC alias (when the owner gives a DCC address) and feedback rows of each switch of `given`, wired
    only as `nodes` holds them frozen and bound to their addresses. MapError on a device that is not frozen."""
    return [row for s in given.labels for row in as_built_rows(nodes, given, s)]


def as_built_rows(nodes: Nodes, given: AsBuilt, s: str) -> list[DeviceMapRow]:
    def owner(ident: str) -> Mapping[str, str]:
        return given.field.get((str(given.level), ident), {})

    own = owner(device_ids.switch_id(s))
    name = own.get("user_name") or f"Switch {s}"
    fb_names = {nr: owner(device_ids.fb_id(s, nr)).get("user_name") or f"FB Switch {s} {nr}" for nr in "NR"}
    turnout = as_built_wiring(frozen_turnout(nodes, name), name)
    fbs = {nr: as_built_wiring(frozen_feedback(nodes, fb), fb) for nr, fb in fb_names.items()}
    dcc = own.get("dcc") or owner(device_ids.dcc_id(s)).get("dcc", "")
    spec = SwitchSpec(
        level=given.level,
        cp=given.cp_of.get(s, ""),
        number=s,
        labels=given.labels[s],
        dcc=dcc,
        jmri=turnout.system,
        alias_notes=f"LCC alias of {name} ({turnout.system})",
    )
    rows = switch_device_rows(spec, turnout, fbs, alias=bool(dcc))
    rows[0]["comment"] = names.jmri_comment(turnout.where, dcc)
    return rows


def as_built_wiring(wired: Wired | None, device: str) -> Wired:
    if wired is None:
        raise MapError(f"{device}: no row in {PINS.name}, and its level's nodes are as built")
    return wired


def hand_thrown_rows(st: MapBuild, group: Group, s: str, note: str) -> None:
    """A hand-thrown switch's turnout row and its DCC twin (device_map_rows.switch_device_rows with no wiring): the
    virtual turnout binds as every main and upper turnout does, with no system name, node or pins, and no feedback
    rows. Sets st.area_of for the switch; st.home stays unset (no node)."""
    st.area_of[s] = (group.level, group.area)
    st.rows.extend(
        cast(
            list[DeviceMapRow],
            switch_device_rows(switch_spec(st, group, s, note), UNWIRED, {}),
        )
    )


class OsBlock(NamedTuple):
    device: Device
    switch: str
    note: str
    detect: bool


def os_block(group: Group, s: str, block: str, ident: str, role: str) -> Device:
    return Device(group.level, group.cp, "block", block, role, ident, trial=block)


def os_rows(st: MapBuild, group: Group, s: str, detect: bool = True) -> None:
    """A switch's OS block row and its occupancy row; a double crossover's one per corner, corner a detected.
    `detect` False: no detector (off the main line)."""
    if s in st.corner_blocks:
        corner_rows(st, group, s, detect)
        return
    halves = crossover_halves(group.level).get(s)
    if halves:
        half_rows(st, group, s, halves, detect)
        return
    block = os_block(group, s, f"OS Switch {s}", device_ids.os_id(s), "os")
    os_block_rows(st, group, OsBlock(block, s, "", detect))


def os_block_rows(st: MapBuild, group: Group, os: OsBlock) -> None:
    block = os.device
    on = st.nodes.pinned(block.user, block.level, st.os_pin_level)
    if on is None and os.detect:
        on = st.nodes.detector(block.user, block.level, group.area, home_of(st, os.switch), st.os_pin_level)
    if on:
        add(st, block, Wired("", on[0], group.place), os.note)
        detected(st, block, on)
        return
    add(st, block, Wired("", "", group.place), os.note if os.detect else ", ".join(filter(None, (os.note, OFF_MAIN))))
    occupancy(st, block, notes=NOT_WIRED if os.detect else NO_DETECTOR)


def crossover_halves(level: int | str) -> dict[str, list[tuple[str, str]]]:
    """{switch: [(half's OS block, its device ID), half a first]} of the single crossovers block_overrides.csv gives
    a block per half on main or upper `level` (kind crossover_half keyed by plan letter; the owner's rule: a
    crossover needs at least two blocks). MapError as block_override_rows.read_block_overrides."""
    out: dict[str, list[tuple[str, str]]] = {}
    for (lv, label), block in sorted(half_blocks().items(), key=lambda kv: kv[1]):
        if lv == int(level):
            out.setdefault(label[:-1], []).append((block, device_ids.os_id(label[:-1], label[-1])))
    return out


def half_rows(st: MapBuild, group: Group, s: str, halves: Sequence[tuple[str, str]], detect: bool) -> None:
    """A single crossover's block per half (crossover_halves), each with its occupancy row: half a keeps the
    switch's detector, half b is wired later (NOT_WIRED), as a double crossover's corners."""
    for block, ident in halves:
        note = f"half {block[-1]} of the single crossover"
        os_half_rows(st, group, OsBlock(os_block(group, s, block, ident, "os"), s, note, detect))


def corner_rows(st: MapBuild, group: Group, s: str, detect: bool) -> None:
    """A double crossover's block per corner, each corner's ID by the schematic leg it serves (xover_corners: {leg:
    block}), in block name order: corner a keeps the switch's detector, the others are wired later (NOT_WIRED)."""
    for leg, block in sorted(st.corner_blocks[s].items(), key=lambda kv: kv[1]):
        note = f"corner {block[-1].upper()} of the double crossover"
        os_half_rows(st, group, OsBlock(os_block(group, s, block, device_ids.os_id(s, leg), CORNER), s, note, detect))


def os_half_rows(st: MapBuild, group: Group, os: OsBlock) -> None:
    block = os.device
    if os.detect and not block.user.endswith("a") and block.user not in st.nodes.pins:
        add(st, block, Wired("", "", group.place), os.note)
        occupancy(st, block, notes=NOT_WIRED)
        return
    os_block_rows(st, group, os)


def part_rows(st: MapBuild) -> list[MasterCells]:
    """The master rows of the parts (links inside an OS block), each on the level of its OS block's row, its
    switch's (a link between the halves of the crossovers 127 and 131 drawn on the upper band is in a main level OS
    block). MapError on a piece at one end of a track, or a part of no main or upper switch's OS block."""
    out = []
    for name, part in sorted(st.lay.parts.items(), key=lambda kv: railroad.natural(kv[0])):
        if name != part["track"]["name"]:
            raise MapError(
                f"{name}: a piece at one end of a main or upper track ({part['why']}); the main and upper "
                "drawing gives each strand one block, so give the whole track to an OS block"
            )
        m = PART_OF_OS.fullmatch(part["part_of"])
        if not m or m.group(1) not in st.switches:
            raise MapError(
                f"{name} (level {part['level']}) is part of {part['part_of']}, the OS block of no main or upper switch"
            )
        lv = str(st.switches[m.group(1)].level)
        ident = track_id(st, name)
        out.append(
            dict(part_row(lv, name, part, trial_of(st, name), ident), cp=line_cp(name, lv, part["track"], st.places))
        )
        st.block_ids[(lv, name)] = ident
    return out


def track_rows(st: MapBuild) -> None:
    """Each main and upper track's block row and occupancy row (a balloon loop's or a split track's, one per half),
    but a part's. MapError on a track ending at a switch of neither level."""
    for t in sorted(st.found, key=lambda t: railroad.natural(t["name"])):
        sws = [v for k, v in t["ends"] if k == "sw" and v is not None]
        stray = [s for s in sws if s not in st.area_of]
        if stray:
            raise MapError(
                f"{t['name']} ends at switch {', '.join(stray)}, which is on neither the main nor the upper level"
            )
        if t["name"] in st.lay.parts:  # a link inside an OS block: its part row, no block or detector
            continue
        split = t["name"] in st.split_names
        for half in sorted(mast_rule.LOOP_HALF.values()) if (t["loop"] or split) else [None]:
            track_half_rows(st, t, sws, half, split)


def track_note(t: Track, half: int | None, split: bool, pinned: bool = False) -> str:
    """The notes of the block row of track `t` (or of its `half`): its length, no detector off the main line, and
    which half it is."""
    cm = round(t["cm"] / 2, 1) if half else t["cm"]
    note = f"{cm} cm" + ("" if t["main"] or pinned else f" {OFF_MAIN}")
    if half and split:
        return note + f", half {half} of the split track ({block_override_rows.OVERRIDES_NAME})"
    if half:
        return note + f", half of the balloon loop from leg {'BC'[half - 1]}"
    return note


def track_half_rows(st: MapBuild, t: Track, sws: list[str], half: int | None, split: bool) -> None:
    """The block row and occupancy row of track `t` (or of its `half`): its detector the owner's pin, none off the
    main line, not wired yet for a second half, else the next free block input (track_detector)."""
    ends_cp = sorted({st.cp_of[v] for v in sws if v in st.cp_of}, key=railroad.natural)
    name, role, level = loop_placeholder(t["name"], half), line_role(t, half), t["level"]
    cp = line_cp(name, level, t, st.places, helix_ends(st.helix))
    pinned = st.nodes.take_pinned(name)
    block = Device(level, cp, "block", name, role, track_id(st, name), trial=trial_of(st, name))
    add(st, block, Wired("", "", " / ".join(ends_cp)), track_note(t, half, split, pinned is not None))
    if pinned:  # the owner's input (wiring.csv)
        detected(st, block, pinned)
    elif not (t["main"] and sws):
        occupancy(st, block, notes=NO_DETECTOR)
    elif half and half > 1:  # wired later: no node or input yet
        occupancy(st, block, notes=NOT_WIRED)
    else:
        detected(st, block, track_detector(st, level, sws))


def track_detector(st: MapBuild, level: int, sws: list[str]) -> DetectorInput:
    """The next free block input for a track of `level` between the switches `sws` (sorted in place, those of the
    track's own level first): on a node of its first switch's area, its own level's turnout nodes first."""
    sws.sort(key=lambda s: st.area_of[s][0] != level)
    area = st.area_of[sws[0]][1]
    node = st.nodes.pick(level, area, "block", prefer=[home_of(st, s) for s in sws if st.area_of[s][0] == level])
    k, packed = st.nodes.take(node, "block")
    return DetectorInput(node, k, packed)


def check_frozen_cps(
    rows: Iterable[DeviceMapRow], cps: frozenset[str], held_devices: set[tuple[str, str]], held_blocks: set[str]
) -> None:
    """A control point wiring.csv holds (frozen) is read from it and proposed for no more: stop on a device the rule
    gave one of its rows (a turnout, feedback or head on a node, or a detector input) that wiring.csv does not
    hold. A switch added to a frozen control point is wired and frozen again (make wiring-freeze)."""
    bad = []
    for r in rows:
        if devices.place(cells(r)).split(devices.LIST)[0] not in cps or not r["node"] or r["role"] == "lcc_alias":
            continue
        if r["layer"] in ("turnout", "fb", "head") and (r["layer"], r["user_name"]) not in held_devices:
            bad.append(f"{r['layer']} {r['user_name']}")
        elif r["layer"] == "occupancy" and r["system_name"] and r["blocks"] not in held_blocks:
            bad.append(f"occupancy of {r['blocks']}")
    if bad:
        raise MapError(
            f"{PINS.name}: control point(s) {', '.join(sorted(cps))} are frozen, but the rule proposes "
            f"{', '.join(sorted(bad))} for them: wire and freeze again (make wiring-freeze CP=...)"
        )


def assign_ports(rows: Iterable[DeviceMapRow]) -> None:
    """Board and pins for turnout and feedback rows, as docs/wiring/README.md lays boards out: turnouts two pins
    each on 12V DNOU8 boards from OU1; feedback N then R on DNIN8 boards from IN1. Heads get theirs when placed
    (Nodes.place_mast: 5V boards after the 12V ones, R Y G on three consecutive pins, a mast's heads on one board,
    pin 8 of the first 5V board kept for detector calibration). Comments become ADR-005's
    "Node: n Turnout: k | OU: b Ports: p,q" (LCC aliases the same); occupancy keeps "Node: n Block: k"."""
    for r in rows:
        m = PIN_RE.match(r["comment"])
        if not m:
            continue
        kind, k = m.group(2), int(m.group(3))
        if kind == "Turnout":
            r["comment"] += f" | OU: {k // 4 + 1} Ports: {2 * (k % 4) + 1},{2 * (k % 4) + 2}"
        elif kind == "Sensor":
            r["comment"] += f" | IN: {k // 8 + 1} Ports: {k % 8 + 1}"
