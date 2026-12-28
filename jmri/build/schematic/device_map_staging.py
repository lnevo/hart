"""Staging's rows of the device master (build_device_map.py): its block layer and its block, occupancy and part rows
(staging_rows). Its switch rows are build_device_map.staging_switch_rows'. The trial keys every level's
line blocks carry (piece_trials, level_trials), the cp of a line block (line_cp) and a part's row (part_row) are
device_map_level_keys', re-exported here: the main and upper build uses them.

Staging is generated like main and upper: its devices are the plan's (its blocks from the
block layer, its switches from the plan graph, staging_switches), each row made by the same makers
(device_map_rows: device_row, switch_device_rows), then the owner's values put over it by the device's ID
(device_map_rows.owner_over; devices_field.csv is keyed by it: a user name there is the
owner's). A staging device with no field row keeps the generated values: a block is numbered as a part is
(part_bean_names), a turnout is bound to its address. This script owns which devices there are and what each holds
(trial_name in staging's switch-and-leg keys, part_of, blocks, description). A staging block change made in PanelPro
is carried by hand into this script's data (block_overrides.csv, plan_overrides.json). A staging detector's wiring
(node and input, so its sensor and wiring) is its level 1 row of wiring.csv (hartlib.layout.wiring, the physical wiring
source), as are its turnouts' and feedback's (build_device_map.staging_switch_rows) and main and upper's pinned
detectors: staging's nodes are as built, so the builder proposes none and a staging device with no wiring row stops.
Any other field fact of a staging device (a block system name, its comment, a DCC address) is the owner's, in its row
of devices_field.csv (ADR-029 amendment), which this script reads and never writes: it writes
devices_generated.csv, and takes a part's numbers from block_numbering.csv, never from its own last rows.

The drawing's tracks come from device_map_schematic; the builder's paths (OVERRIDES, OUT through device_files) are read
from build_device_map when a function runs (device_map_schematic.builder), as they are then: that module imports this
one, so this one does not import it at load.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from collections.abc import Iterable, Mapping, Sequence
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import block_layer  # noqa: E402  the one block process for every level
import block_override_rows  # noqa: E402
import mast_plan  # noqa: E402
from map_error import MapError  # noqa: E402
from plan_bands import Bands, HelixEntry, band_levels  # noqa: E402
from plan_tracks import Joined, Runs, Track  # noqa: E402
from device_map_inputs import (  # noqa: E402  the readers
    CPS,
    PINS,
    STAGING_LEVEL,
    STAGING_SHEET,
    STATIONS,
    Places,
    StagingPin,
    helix_pins,
    read_places,
    read_staging_pins,
    staging_cps,
)
from device_map_rows import (  # noqa: E402  every level's
    WRITER,
    Device,
    MasterRow,
    Wired,
    check_unique,
    device_row,
    owner_over,
)
from device_map_schematic import (  # noqa: E402
    block_overrides,
    builder,
    helix_tracks,
    home_and_posts,
    line_role,
    named_tracks,
)
from device_map_level_keys import (  # noqa: E402,F401  every level's trial keys, line cp and part row; re-exported
    BandRefs,
    BandRows,
    end_switches,
    helix_ends,
    level_keys,
    level_trials,
    line_cp,
    part_row,
    piece_keys,
    piece_trials,
    staging_keys,
    staging_trials,
)
from device_map_staging_beans import (  # noqa: E402,F401  staging's part bean numbers; re-exported
    BEAN_NAME,
    PART_BLOCK_FIRST,
    Beans,
    NameMemory,
    part_bean_names,
    staging_part_names,
    taken_bean_names,
)
from hartlib.layout import device_ids, devices, level_devices  # noqa: E402
from hartlib.layout import layer_files, railroad  # noqa: E402

natural = railroad.natural
occupancy_user = level_devices.occupancy_user
FIELD_LAYERS = ("block", "occupancy")
FieldKey = tuple[str, str]  # (layer, device ID): how the owner's field rows are found (hartlib.layout.devices.KEY)


def staging_field(files: devices.Files | None = None) -> dict[FieldKey, MasterRow]:
    """{(layer, device ID): full row} of the field file's staging rows of FIELD_LAYERS: the devices the owner says
    staging has, this script's input for them, keyed by ID, so a row keeps its owner's user name when the generated
    name changes. Read from devices_field.csv alone, never from this script's last output."""
    return {
        (f["layer"], f["id"]): {c: f[c] for c in devices.COLUMNS}
        for f in devices.field_index(files or builder().device_files()).values()
        if f["level"] == STAGING_LEVEL and f["layer"] in FIELD_LAYERS
    }


def staging_layer(
    bands: Bands, joined: Joined, runs: Runs, exceptions: Path | None = None
) -> tuple[block_layer.Layer, int, list[Track]]:
    """(block_layer.layer of the staging band, its band index, its tracks): the one block process over staging's
    drawing and block_overrides.csv (`exceptions`, default block_overrides()), every kind of its rows from that one
    file."""
    bdm = builder()
    exceptions = exceptions or block_overrides()
    overrides = layer_files.read("plan_overrides", STAGING_SHEET, bdm.OVERRIDES.parent)
    levels = band_levels(overrides)
    found = named_tracks(bands, joined, runs, overrides)
    try:
        cps = railroad.read_interlockings(CPS, (1,))
    except railroad.FactsError as exc:
        raise MapError(str(exc)) from exc
    cp_of = {s: r.name for r in cps for s in r.switches}
    _home, posts = home_and_posts(
        mast_plan.Drawn(bands, joined, found, levels),
        mast_plan.HomeRules(
            cp_of, None, block_override_rows.read_block_splits(exceptions, found, levels), railroad.no_train_pairs(cps)
        ),
    )
    split = block_layer.split_edges(found, levels, exceptions, bdm.OVERRIDES.parent)
    given = block_layer.Given(
        split, block_layer.read_exceptions(found, bands, levels, exceptions), posts=posts, data=bdm.OVERRIDES.parent
    )
    lay = block_layer.layer(bands, runs, found, levels, given)
    if len(lay.bands) != 1:
        raise MapError(f"staging is drawn on {len(lay.bands)} bands; its trial names need one")
    return lay, next(iter(lay.bands)), found


def wire_occupancy(row: Mapping[str, str], pin: StagingPin) -> MasterRow:
    """`row` (a staging occupancy row) with its wiring cells from its pin: node, sensor and wiring."""
    return dict(row, node=str(pin.node), system_name=pin.sensor, jmri_name=pin.sensor, wiring=pin.wiring)


def new_spare(pin: StagingPin) -> MasterRow:
    """The row of a spare input (a wiring.csv detector with no block, or one whose block is now a part): named by its
    input, detector none. wiring.csv makes it; it has no field row."""
    row = dict.fromkeys(devices.COLUMNS, "")
    row.update(
        level=STAGING_LEVEL,
        layer="occupancy",
        role="spare",
        user_name=f"unused {pin.input}",
        assignment="spare",
        detector="none",
        written_by=WRITER,
    )
    row = wire_occupancy(row, pin)
    row["id"] = device_ids.spare_id(row["system_name"])
    row["description"] = devices.describe(row)
    return row


def wire_block(row: Mapping[str, str], node: int, k: int) -> MasterRow:
    """`row` (a staging block row) with its detector's node, and its comment: the field file's words with the
    detector's "occupancy Block <n>-<k> / M2S<id>" put where devices.OCCUPANCY_MARK stands. MapError when the field
    comment has no mark to fill."""
    pin = StagingPin(0, row["user_name"], node, k)
    if devices.OCCUPANCY_MARK not in row["jmri_comment"]:
        raise MapError(
            f"{devices.FIELD_FILE}: staging block {row['user_name']}: its jmri_comment "
            f"{row['jmri_comment']!r} has no {devices.OCCUPANCY_MARK} for its detector's "
            f'"occupancy {pin.input} / {pin.sensor}" ({PINS.name})'
        )
    return dict(
        row,
        node=str(node),
        jmri_comment=devices.fill_occupancy(row["jmri_comment"], f"occupancy {pin.input} / {pin.sensor}"),
    )


class StagingBlocks(NamedTuple):
    """Staging's drawn blocks and what staging_rows' steps read of them. `prior` (the owner's field rows not yet
    used) and `bad` (the problems found) are filled in place by the steps, in order, so the error text keeps one
    order."""

    lay: block_layer.Layer
    bi: int  # the staging band's index
    trials: dict[str, str]  # {row name: trial_name} (staging_keys)
    ids: dict[str, str]  # {row name: device ID} (staging_keys)
    blocks: set[str]  # the OS blocks and track blocks (not the parts)
    helix_rows: dict[str, HelixEntry]  # helix_tracks()
    helix: set[str]  # the helix blocks
    prior: dict[FieldKey, MasterRow]  # staging_field: {(layer, device ID): field row}
    bad: list[str]


class StagingWiring(NamedTuple):
    """Staging's detectors as wiring.csv has them (read_staging_pins), each block's pin by its device ID (a pin finds
    its block so: the drawn name of an OS block is the rule's, its row's name may be the owner's), and the helix
    blocks' pins on their main or upper rows (helix_pins)."""

    pins: list[StagingPin]
    pin_of: dict[str, StagingPin]
    on_helix: dict[str, tuple[int, int]]


class StagingRows(NamedTuple):
    """staging_rows' result: the block and occupancy rows, and `drawn`, {block id: the block's generated name} (a
    row may hold the owner's name in its place; parts are not in it)."""

    rows: list[MasterRow]
    drawn: dict[str, str]


class StagingSources(NamedTuple):
    exceptions: Path | None = None
    pins: Path | None = None
    places: Places | None = None
    part_names: NameMemory | None = None


class _RowSources(NamedTuple):
    beans: Mapping[str, Beans]
    cp_of: Mapping[str, str]
    wired: StagingWiring


def staging_rows(
    bands: Bands,
    joined: Joined,
    runs: Runs,
    files: devices.Files | None = None,
    sources: StagingSources = StagingSources(),
) -> StagingRows:
    """Staging's block and occupancy rows of the master: the one block process's blocks and parts of the staging
    band (staging_layer), each block row and its occupancy row generated (device_map_rows.device_row: its role from
    its id or its track's ends, an OS block's cp its interlocking's, a comment marking its detector, a detector's
    notes and detector cells) with the owner's field row of its device ID over it (owner_over; devices_field.csv,
    staging_field: the system and layout-block names, comment, notes, detector, stop, dcc and an OS block's control
    point); a block with no field row is numbered as a part is (assignment virtual, part_bean_names). A line block's
    cp, and its sensor's, is line_cp's (the places it joins, `places`: read_places by default), never the owner's;
    this script owns the rest (trial_name, part_of, blocks, written_by, description). The wiring is wiring.csv's
    (level 1 detectors, read_staging_pins; a helix block's, its main or upper row): an occupancy row's node, sensor
    and wiring, a block row's node and the occupancy text in its comment (wire_block), and the spare inputs (no block,
    or a block that is now a part), each row "unused Block <n>-<k>" (new_spare); `pins` (default the committed file).
    A helix block's occupancy row is the level of its helix switch's (main or upper), not staging's: the block is one
    across levels. A part's beans, and those of a block whose field row gives no bean names, take the numbers of
    block_numbering.csv (`part_names`, default staging_part_names), else the next free. The result is a StagingRows:
    the rows and `drawn`. MapError on a field row the drawing has no block for, a block that is now a part while its field rows stand (the owner's cells would be lost: remove them), a detector block with no pin, or
    a pin whose block staging does not
    have or is a helix block."""
    exceptions, pins, places, part_names = sources
    f = files or builder().device_files()
    s = _staging_blocks(bands, joined, runs, f, exceptions)
    # staging's parts, and a block the owner has no field row for, carry their block names here, where main and
    # upper's take theirs from block_numbering.csv (build_device_map.block_beans)
    beans = _bean_names(s, _unnamed_blocks(s), staging_part_names(f) if part_names is None else part_names)
    wired = _staging_wiring(pins, f)
    _check_pins(s, wired.pins)
    named, drawn = _block_and_part_rows(s, _RowSources(beans, staging_cps(), wired))
    _part_comments(s, named)
    _line_cps(s, named, read_places() if places is None else places)
    occupancy = _occupancy_rows(s, named, beans, wired.pin_of)
    spares = _spare_rows(s, wired.pins)
    if s.prior:
        s.bad.append(
            f"staging rows of {devices.FIELD_FILE} the drawing has no block for: "
            + ", ".join(
                f"{layer} {r['user_name'] or '(no name)'} (id {did})" for (layer, did), r in sorted(s.prior.items())
            )
        )
    if s.bad:
        raise MapError("; ".join(s.bad))
    out = list(named.values()) + sorted(occupancy + spares, key=lambda r: natural(r["user_name"]))
    check_unique(out, "staging's block and occupancy rows")
    return StagingRows(out, drawn)


def _staging_wiring(pins: Path | None, files: devices.Files) -> StagingWiring:
    """Staging's detectors from wiring.csv (`pins`, default the committed file), named from the master `files`."""
    staging_pins = read_staging_pins(pins, files=files)
    helix = layer_files.read("plan_overrides", "main_upper", builder().OVERRIDES.parent).get("helix", {})
    return StagingWiring(staging_pins, {p.id: p for p in staging_pins if p.id}, helix_pins(pins, helix))


def _staging_blocks(
    bands: Bands, joined: Joined, runs: Runs, files: devices.Files, exceptions: Path | None
) -> StagingBlocks:
    """The staging band's block layer (staging_layer), its rows' trial names and device IDs, the helix blocks and the
    owner's staging field rows."""
    lay, bi, _found = staging_layer(bands, joined, runs, exceptions)
    trials, ids = staging_keys(bands[bi][1], lay, bi)
    helix_rows = helix_tracks()
    return StagingBlocks(
        lay,
        bi,
        trials,
        ids,
        set(lay.bands[bi]["os"].values()) | set(lay.tracks),
        helix_rows,
        {h["block"] for h in helix_rows.values()},
        staging_field(files),
        [],
    )


def _unnamed_blocks(s: StagingBlocks) -> list[str]:
    """The blocks this script numbers because the owner gives them no bean names: no field row, or one with neither
    jmri_name nor layout_block. A row with one of the two is a problem (the other would not match it), put in
    s.bad."""
    unnamed = []
    for n in sorted(s.blocks, key=natural):
        fr = s.prior.get(("block", s.ids.get(n, "")))
        if n not in s.ids or (fr is not None and fr["jmri_name"] and fr["layout_block"]):
            continue
        if fr is not None and (fr["jmri_name"] or fr["layout_block"]):
            s.bad.append(
                f"{devices.FIELD_FILE}: staging block {fr['user_name'] or n} (id {s.ids[n]}): it gives "
                f"{'jmri_name' if fr['jmri_name'] else 'layout_block'} but not "
                f"{'layout_block' if fr['jmri_name'] else 'jmri_name'}; give both, or neither for the "
                "builder's numbers"
            )
            continue
        unnamed.append(n)
    return unnamed


def _bean_names(s: StagingBlocks, unnamed: list[str], part_names: NameMemory) -> dict[str, Beans]:
    """{part or unnamed block: (jmri_name, layout_block)} (part_bean_names). The memory is by device ID
    (staging_part_names), so a block the owner renames keeps its numbers. MapError naming staging's parts."""
    mine, taken = part_names
    numbered = list(s.lay.parts) + unnamed
    try:
        return part_bean_names(numbered, {n: mine[s.ids[n]] for n in numbered if s.ids.get(n) in mine}, taken)
    except MapError as exc:
        raise MapError(f"staging parts: {exc}") from exc


def _check_pins(s: StagingBlocks, staging_pins: Iterable[StagingPin]) -> None:
    """A pin on a helix block (its detector is its main or upper row's), or on a block staging does not draw, is a
    problem, put in s.bad. Pins match by device ID: a pin's name may be the owner's."""
    helix_ids = {s.ids[n] for n in s.helix if n in s.ids}
    drawn_ids = {s.ids[n] for n in s.blocks | set(s.lay.parts) if n in s.ids}
    for p in staging_pins:
        if p.id in helix_ids:
            s.bad.append(
                f"{PINS.name} line {p.line}: {p.block} is a helix block; its detector is its main or upper row's"
            )
        elif p.id and p.id not in drawn_ids:
            s.bad.append(f"{PINS.name} line {p.line}: staging has no block {p.block} ({p.id})")


def _owned(s: StagingBlocks, beans: Mapping[str, Beans], generated: Mapping[str, str]) -> MasterRow:
    """The master row of a staging device from its generated row (device_map_rows.device_row form), with the
    owner's values over it (device_map_rows.owner_over: the field row of its id, if any, hartlib.layout.devices.KEY, taken
    out of s.prior). A block numbered here (`beans`) is virtual on those names, as a part is (part_bean_names)."""
    row = devices.master_row(generated, WRITER)
    field = s.prior.pop((row["layer"], row["id"]), None)
    if row["layer"] == "block" and row["user_name"] in beans:
        row.update(assignment="virtual", jmri_name=beans[row["user_name"]][0], layout_block=beans[row["user_name"]][1])
    row = owner_over(row, field)
    row["description"] = devices.describe(row)
    return row


def _block_role(lay: block_layer.Layer, name: str, did: str) -> str:
    """A staging block's generated role: an OS block's by its id (a crossover half's corner), a line block's from
    its track's ends (device_map_schematic.line_role), "track" where the ends give none. The owner's role goes over
    it."""
    if did.startswith("os:"):
        return "xover_corner" if ":A-" in did else "os"
    track, half = lay.tracks[name]
    try:
        return line_role(track, half)
    except MapError:
        return "track"


def _drop(prior: dict[FieldKey, MasterRow], layer: str, name: str, did: str = "") -> list[str]:
    """Take the field rows of `layer` with the id `did` (when known) or named `name` out of `prior` (a field row's
    user name may be empty: the generated name stands); `name` once per row taken."""
    keys = [k for k, r in prior.items() if k[0] == layer and ((did and k[1] == did) or r["user_name"] == name)]
    for k in keys:
        prior.pop(k)
    return [name for _k in keys]


def _block_and_part_rows(s: StagingBlocks, src: _RowSources) -> tuple[dict[str, MasterRow], dict[str, str]]:
    """{drawn name: row} of staging's blocks and parts, in name order (a row may hold the owner's name), and
    {block id: generated name} of the blocks."""
    named: dict[str, MasterRow] = {}
    drawn: dict[str, str] = {}
    for name in sorted(s.blocks | set(s.lay.parts), key=natural):
        if name in s.lay.parts:
            named[name] = _part_block_row(s, src.beans, name)
            continue
        if name not in s.ids:
            s.bad.append(f"staging block {name}: the plan gives it no ends, so no device ID")
            _drop(s.prior, "block", name)  # one error for it, not a second "no block" one
            _drop(s.prior, "occupancy", occupancy_user(name))
            continue
        did = s.ids[name]
        named[name] = _block_row(s, src, name, did)
        drawn[did] = name  # its generated name: the caller follows the owner's rename on every level
    return named, drawn


def _part_block_row(s: StagingBlocks, beans: Mapping[str, Beans], name: str) -> MasterRow:
    """The row of a part, on its numbered beans. A block that became a part while its field rows stand is a problem
    (its own cells would be lost, so the owner decides): put in s.bad and those rows taken out of s.prior. Its cp is
    line_cp's of its own track and its comment names its block's detector, both set later (_line_cps,
    _part_comments)."""
    part = s.lay.parts[name]
    was = [
        (layer, k, s.prior[layer, k]["user_name"])
        for layer, k in (("block", s.ids[name]), ("occupancy", device_ids.det_id(s.ids[name])))
        if (layer, k) in s.prior
    ]
    if was:
        s.bad.append(
            f"staging block {name} is now part of {part['part_of']} ({block_override_rows.OVERRIDES_NAME}), but "
            f"{devices.FIELD_FILE} still has its "
            + " and ".join(f"{layer} row {n}" for layer, _k, n in was)
            + ": remove them (its detector's input becomes a spare)"
        )
        for layer, k, _n in was:
            s.prior.pop((layer, k))
    row = part_row(STAGING_LEVEL, name, part, s.trials[name], s.ids[name])
    row.update(assignment="virtual", jmri_name=beans[name][0], layout_block=beans[name][1])
    row["description"] = devices.describe(row)
    return row


def _block_row(s: StagingBlocks, src: _RowSources, name: str, did: str) -> MasterRow:
    """The row of a block, generated as main and upper's are (device_map_rows.device_row); its comment marks where
    its detector goes (wire_block fills it from its pin, or its helix pin), and the owner's words go over it. A
    comment that marks a detector no pin wires is a problem, put in s.bad."""
    beans, cp_of, wired = src
    pin = wired.pin_of.get(did)
    at = (pin.node, pin.k) if pin else wired.on_helix.get(did)
    cp = cp_of.get(did.split(":")[1], "") if did.startswith("os:") else ""
    comment, trial = f"{name}; {devices.OCCUPANCY_MARK}" if at else name, s.trials[name]
    block = Device(STAGING_LEVEL, cp, "block", name, _block_role(s.lay, name, did), did, trial=trial)
    row = _owned(s, beans, device_row(block, Wired("", "", comment)))
    if at is not None:
        try:
            row = wire_block(row, *at)
        except MapError as exc:
            s.bad.append(str(exc))
    elif devices.OCCUPANCY_MARK in row["jmri_comment"]:
        s.bad.append(
            f"{devices.FIELD_FILE}: staging block {name}: its jmri_comment marks "
            f"{devices.OCCUPANCY_MARK}, but no {PINS.name} pin wires it"
        )
    return row


def _part_comments(s: StagingBlocks, named: dict[str, MasterRow]) -> None:
    """Each part's JMRI comment: where it is, and its block's detector (its occupancy sensor, as rewired on this
    build). A part whose block has the owner's name names that. A part whose block has no row, or no occupancy in
    its comment, is a problem, put in s.bad."""
    block_rows = {n: r for n, r in named.items() if r["role"] != "part"}
    for name, r in named.items():
        if r["role"] != "part":
            continue
        of = block_rows.get(r["part_of"])
        if of is None:
            s.bad.append(
                f"staging part {r['user_name']}: its block {r['part_of']} has no row to take its detector from"
            )
            continue
        m = re.search(r"occupancy .*$", of["jmri_comment"])
        if not m:
            s.bad.append(f"staging part {r['user_name']}: its block {r['part_of']} has no occupancy in its comment")
            continue
        if of["user_name"] != r["part_of"]:
            r["notes"] = r["notes"].replace(f"part of {r['part_of']} (", f"part of {of['user_name']} (")
            r["part_of"] = of["user_name"]
            r["description"] = devices.describe(r)
        ends = " to ".join(f"Switch {sw}" for sw in end_switches(s.lay.parts[name]["track"]))
        r["jmri_comment"] = f"Part of {r['part_of']}, the track from {ends}; {m.group(0)}"


def _line_cps(s: StagingBlocks, named: dict[str, MasterRow], places: Places) -> None:
    """A line block's cp is the rule's and the owner's additions (line_cp), not the field's. A station that lists a
    track staging has no block for is a problem, put in s.bad."""
    staging_names = s.blocks | set(s.lay.parts)
    s.bad.extend(
        f"{STATIONS.name}: {', '.join(places.tracks[t])} lists {t.removeprefix('Track ')} in its tracks, "
        "which is no staging block"
        for t in sorted(places.tracks)
        if t not in staging_names
    )
    for name, r in named.items():
        if r["role"] in devices.LINE_ROLES:
            track = s.lay.parts[name]["track"] if r["role"] == "part" else s.lay.tracks[name][0]
            r["cp"] = line_cp(name, STAGING_LEVEL, track, places, helix_ends(s.helix_rows))


def _occupancy_rows(
    s: StagingBlocks, named: Mapping[str, MasterRow], beans: Mapping[str, Beans], pin_of: Mapping[str, StagingPin]
) -> list[MasterRow]:
    """The occupancy row of each block but a helix block's (its row is its main or upper level's), wired from its
    pin. A block with no pin is a problem, put in s.bad (a block with no device ID is already there). `named`:
    _block_and_part_rows, which has a row for every block with a device ID."""
    occupancy = []
    for b in sorted(s.blocks - s.helix, key=natural):
        if b not in s.ids:
            continue
        block = named[b]
        did = device_ids.det_id(s.ids[b])
        pin = pin_of.get(s.ids[b])
        if pin is None:
            f = s.prior.pop(("occupancy", did), None)
            s.bad.append(
                f"staging block {b}: its detector {(f or {}).get('user_name') or occupancy_user(b)} has no "
                f"level 1 row in {PINS.name}"
            )
            continue
        name = block["user_name"]
        row = _owned(
            s,
            beans,
            device_row(
                Device(STAGING_LEVEL, block["cp"], "occupancy", occupancy_user(name), block["role"], did, pin.sensor),
                Wired(pin.sensor, pin.node, pin.wiring),
                f"blocks {name}",
                blocks=name,
                detector="wired",
            ),
        )
        occupancy.append(wire_occupancy(dict(row, cp=block["cp"], blocks=name), pin))
    return occupancy


def _spare_rows(s: StagingBlocks, staging_pins: Sequence[StagingPin]) -> list[MasterRow]:
    """The spare inputs: a pin with no block, and a pin whose block is now a part (its rails are still on that
    input). wiring.csv makes their rows, so a field row for one is a problem, put in s.bad."""
    part_ids = {s.ids[n] for n in s.lay.parts if n in s.ids}
    spares = [new_spare(p) for p in staging_pins if not p.id or p.id in part_ids]
    taken_spare = [
        n for p in staging_pins for n in _drop(s.prior, "occupancy", f"unused {p.input}", device_ids.spare_id(p.sensor))
    ]
    s.bad.extend(
        f"{devices.FIELD_FILE}: occupancy {n} is a spare input of {PINS.name}, which makes its row: "
        "remove the field row"
        for n in taken_spare
    )
    return spares
