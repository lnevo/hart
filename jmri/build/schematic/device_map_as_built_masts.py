"""An as-built level's masts and heads; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

import device_map_level_masts as dmlm
import le_common
import strand_keys
import virtual_mast_names
from device_map_inputs import CPS, LOWER, LOWER_LEVEL, STATIONS, lower_level_nodes
from device_map_level_keys import lower_level_keys
from device_map_mast_place import generate, plan, virtual_masts
from device_map_mast_records import (
    DeviceCells,
    MissingLengths,
    PlanFacts,
    RuleError,
    SolvedSheet,
    LowerLevelLayer,
    LowerLevelMast,
    LowerLevelMasts,
    WiredHead,
)
from device_map_records import VirtualNames
from device_map_schematic import builder, lower_level_layer
from hartlib.core import paths
from hartlib.layout import block_lengths, device_ids, devices, drawing_keys, level_masts, railroad, wiring
from map_error import MapError
from schematic.mast_plan import MastPlan
from schematic.plan_tracks import Band

MASTER = paths.rel(devices.MASTER)
FACTS = railroad.DEVICE_FACTS  # the device map's fact columns; a mast row fills switch, facing, protects, dir
INTERNAL_HEAD_NOTE = "internal, not wired"
WIRING_TEXT = devices._NODE_TEXT  # a wired head's comment is its wiring (Node: ...), as the master tells it
LAYERS = ("mast", "head")


class MastInputs(NamedTuple):
    layer: LowerLevelLayer
    cp_of: Mapping[str, str]  # {switch: its desk area}
    locks: Mapping[str, str]  # {switch: its interlocking}
    no_train: frozenset[frozenset[str]]


class OwnerCells(NamedTuple):
    field: Mapping[str, Mapping[str, str]]  # field_by_id
    wired: Mapping[str, WiredHead]  # wired_heads


def lower_level_masts(sheet: SolvedSheet, rows: Sequence[Mapping[str, str]], files: devices.Files) -> LowerLevelMasts:
    """The lower level's masts by the rule over `rows` (the master's rows as the builder writes them), with the owner's
    cells and the last virtual ordinals of `files`: made_masts of the general path's inputs."""
    field = field_by_id(files)
    owned = OwnerCells(field, wired_heads(field, files=files))
    inputs = lower_level_mast_inputs(sheet, rows)
    planned = plan(sheet, inputs.layer, inputs.locks, inputs.no_train)
    old = dmlm.master_virtual_names(files, (LOWER_LEVEL,), "system_name")
    return made_masts(inputs, planned, rows, owned, old)


def made_masts(
    inputs: MastInputs, planned: MastPlan, rows: Sequence[Mapping[str, str]], owned: OwnerCells, old: VirtualNames
) -> LowerLevelMasts:
    """The masts of `planned`: {"placed": generate's and virtual_masts' masts, final names, in number then name order,
    "rows": their mast and head rows (device_rows), "facts": plan_facts}. `old`: the virtual masts' last names."""
    layer, cp_of = inputs.layer, inputs.cp_of
    gen = generate(layer, planned)
    check_control_points(gen, planned, cp_of)
    for m in gen:  # the cp column names the control point (the drawings') of the mast's switch
        m["cp"] = cp_of[m["toward"]]
    vgen = virtual_masts(layer.band, planned, cp_of, layer.stored)
    placed = gen + vgen
    block_ids = {r["user_name"]: r["id"] for r in rows if r["level"] == LOWER_LEVEL and r["layer"] == "block"}
    idents = mast_ids(layer.band, placed, block_ids)
    owner_names(placed, idents, owned.field)
    ids = {m["mast"]: i for m, i in zip(placed, idents)}
    made = device_rows(placed, ids, owned.wired, owned.field, virtual_names(vgen, ids, old))
    taken = [r["system_name"] for r in made if r["layer"] == "mast"]
    if len(set(taken)) != len(taken):
        raise RuleError(f"two masts share a system name: {sorted({x for x in taken if taken.count(x) > 1})}")
    placed.sort(key=lambda m: (mast_number(m["mast"]), m["mast"]))
    return LowerLevelMasts(placed=placed, rows=made, facts=plan_facts(placed))


def lower_level_mast_inputs(sheet: SolvedSheet, rows: Sequence[Mapping[str, str]]) -> MastInputs:
    """What device_map_mast_place's plan, generate and virtual_masts read of the lower level: the solved drawing's
    blocks under the names `rows` (the master's rows as the builder writes them) give their IDs, and their plan
    lengths."""
    areas = railroad.read_desk_areas(STATIONS)
    cp_of = {s: a.name for a in areas if a.level == LOWER for s in a.switches}
    interlockings = railroad.read_interlockings(CPS)
    check_level_rows(rows, interlockings)
    mine = [i for i in interlockings if i.level == LOWER]
    lay, bi, _found = lower_level_layer(*sheet)
    band = sheet.bands[bi][1]
    trials, ids = lower_level_keys(band, lay, bi)
    keys = drawn_rows(rows, band, trials, ids)
    names = {name: keys.rows[(LOWER_LEVEL, ident)]["user_name"] for name, ident in ids.items()}
    blocks = {sid: [names[b] for b in held] for sid, held in lay.rows[bi].items()}
    locks = switch_locks(mine, cp_of)
    layer = LowerLevelLayer(
        band=band,
        names={"os": {n: names[b] for n, b in lay.bands[bi]["os"].items()}, "blocks": blocks},
        cm=plan_cm(keys, blocks),
        parts=keys.parts(),
        stored=strand_keys.lower_level_names(band, builder().OVERRIDES.parent),
    )
    return MastInputs(layer, cp_of, locks, railroad.no_train_pairs(mine))


def check_level_rows(rows: Sequence[Mapping[str, str]], interlockings: list[railroad.Interlocking]) -> None:
    """The rules every level's rows keep, on the lower level's as they are about to be written."""
    import check_device_master

    lines = [
        (n, dict(r))
        for n, r in enumerate(rows, 2)
        if r["level"] == LOWER_LEVEL and r["role"] not in devices.OUT_OF_MAPS
    ]
    cps = check_device_master.control_points(interlockings, STATIONS)
    places = check_device_master.known_places(interlockings, STATIONS)
    bad = check_device_master.row_problems(lines, cps, MASTER, check_device_master.CpRules({}, places))
    if bad:
        raise RuleError("; ".join(bad))


def drawn_rows(
    rows: Sequence[Mapping[str, str]], band: Band, trials: Mapping[str, str], ids: Mapping[str, str]
) -> drawing_keys.Keys:
    """The lower level's turnout and block rows by drawing key; RuleError unless they are the drawing's, each key on the
    row of its own device ID."""
    try:
        keys = drawing_keys.read((LOWER_LEVEL,), rows=rows)
    except drawing_keys.DrawingKeyError as exc:
        raise RuleError(f"{MASTER}: {exc}") from exc
    drawn = {key: ids[name] for name, cell in trials.items() for key in drawing_keys.keys_of({"trial_name": cell})}
    turnouts, _os, _refs = strand_keys.placeholders(band)
    drawn |= {key: device_ids.switch_id(key.removeprefix("Switch ")) for key in turnouts.values()}
    held = {key: ident for key, (_level, ident) in keys.ids.items()}
    bad = [
        f"{key} is {drawn.get(key, 'nothing')} on the lower level drawing and {held.get(key, 'no row')} here"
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
        p.id: p.plan_in * 2.54 for p in block_lengths.read_plan(block_lengths.PLAN).values() if p.level == LOWER_LEVEL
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
    bad = [
        f"{i.name}: switch {s} is no lower level switch" for i in interlockings for s in i.switches if s not in cp_of
    ]
    if bad:
        raise RuleError(f"{CPS.name}: " + "; ".join(bad))
    return {s: i.name for i in interlockings for s in i.switches}


def internal_head(user: str, level: int = LOWER) -> str:
    """The internal system name of a head from its user name and level (level_masts.head_name, the level's prefix
    from HEAD_PREFIXES): "Head 24RA Top" on the lower level -> IH:HART:C1:24RA_Top. RuleError on a user name that is not
    Head <key>[ Top| Bottom]."""
    try:
        return level_masts.head_name(user, level)
    except ValueError as exc:
        raise RuleError(str(exc)) from exc


def field_by_id(files: devices.Files) -> dict[str, dict]:
    """{id: field row} of the lower level's mast and head rows in devices_field.csv (the owner's cells), from the field
    file alone, by ID."""
    return {
        f["id"]: dict(f)
        for f in devices.field_index(files).values()
        if f["level"] == LOWER_LEVEL and f["layer"] in LAYERS
    }


def wired_heads(
    field: Mapping[str, Mapping[str, str]], path: Path | None = None, files: devices.Files | None = None
) -> dict[str, WiredHead]:
    """{head id: its wired values} of wiring.csv's level 1 head rows (`path`, default the committed file), the
    physical wiring source: system_name and jmri_name (the address), node and comment (its wiring text) from there,
    notes from the head's field row (`field`, field_by_id), else wiring.csv's, else "wired". RuleError on a wired
    head on a node that is not the lower level's, a wiring.csv row that is no head of a lower level mast, or a field
    head row wiring.csv does not list."""
    try:
        heads = [w for w in wiring.read(path, levels=(LOWER,), files=files) if w.level == LOWER and w.kind == "head"]
        nodes = lower_level_nodes()
    except (railroad.FactsError, MapError) as exc:
        raise RuleError(str(exc)) from exc
    bad = [
        f"{wiring.PATH.name} line {w.line}: {w.device} is on node {w.node}, no lower level node "
        f"({', '.join(map(str, sorted(nodes)))})"
        for w in heads
        if w.node not in nodes
    ]
    out: dict[str, WiredHead] = {}
    for w in heads:
        if not w.mast.startswith("Mast ") or not w.place:
            bad.append(f"{wiring.PATH.name} line {w.line}: {w.id!r} is no head of a lower level mast")
            continue
        f = field.get(w.id)
        out[w.id] = WiredHead(
            system_name=w.address,
            jmri_name=w.address,
            node=str(w.node),
            comment=w.wiring_text,
            notes=(f or {}).get("notes") or w.notes or "wired",
        )
    for ident in sorted(i for i, f in field.items() if f["layer"] == "head" and i not in out):
        bad.append(
            f"{devices.FIELD_FILE}: head {ident} has no head row in {wiring.PATH.name}: add its wiring there, "
            "or remove the field row"
        )
    if bad:
        raise RuleError("; ".join(bad))
    return out


def mast_ids(band: Band, placed: Sequence[LowerLevelMast], block_ids: Mapping[str, str]) -> list[str]:
    """The device ID of each mast of `placed` (generate's and virtual_masts', in order; hartlib.layout.device_ids): a home
    mast's by the label of the switch node it stands at, its leg and the way it looks (an anchor mast too: the plan
    puts it at that leg), at a single crossover's half with the half its OS block's ID gives (mast:7:A-13C:B:east:
    both halves carry the label 7); an intermediate's or a hidden mast's by the device ID of the block it faces
    (`block_ids`: {block user name: device ID} of the lower level's block rows) and the way it looks. RuleError on a
    facing block with no ID, or two masts with one ID."""
    halves = {
        n: ident.split(":", 2)[2] for n, (_ph, ident) in strand_keys.os_keys(band).items() if ident.count(":") == 2
    }
    out: list[str] = []
    bad: list[str] = []
    for m in placed:
        try:
            if m["role"] == "home":
                label = le_common.bare(band["nodes"][m["node"]].get("label"))
                out.append(device_ids.home_mast_id(label, m["leg"], m["dir"], halves.get(m["node"], "")))
                continue
            if m["facing"] in block_ids:
                out.append(device_ids.block_mast_id(block_ids[m["facing"]], m["dir"]))
                continue
        except ValueError as exc:
            out.append("")
            bad.append(f"{m['mast']}: {exc}")
            continue
        out.append("")
        bad.append(f"{m['mast']} faces {m['facing']}, which has no lower level block row with a device ID")
    twice = sorted({i for i in out if i and out.count(i) > 1})
    bad += [f"two masts have device ID {i}" for i in twice]
    if bad:
        raise RuleError("; ".join(bad))
    return out


def owner_names(placed: Sequence[LowerLevelMast], ids: Sequence[str], field: Mapping[str, Mapping[str, str]]) -> None:
    """Give each mast of `placed` the owner's name, its field row's user_name by its ID (`field`, field_by_id), in
    place: the owner's name wins, and its heads are named from it. RuleError on a name out of
    the grammar (device_map_level_masts.owner_name, every level's rule) or one two masts would take."""
    bad = []
    for m, ident in zip(placed, ids):
        try:
            name = dmlm.owner_name(ident, m["mast"], (field.get(ident) or {}).get("user_name") or "")
        except MapError as exc:
            bad.append(str(exc))
            continue
        if name:
            m["generated"], m["mast"] = m["mast"], name
    taken = [m["mast"] for m in placed]
    bad += [
        f"two masts are named {x} (an owner's name in {devices.FIELD_FILE} takes a generated one?)"
        for x in sorted({x for x in taken if taken.count(x) > 1})
    ]
    if bad:
        raise RuleError("; ".join(bad))


def virtual_names(vgen: Sequence[LowerLevelMast], ids: Mapping[str, str], old: VirtualNames) -> dict[str, str]:
    """{mast: system name} of the virtual masts: each keeps the system name its row had by its ID (a
    VirtualSignalMast's ordinal, $1001 ...; `old`: device_map_level_masts.master_virtual_names of the lower level), and
    a new one takes the next ordinal of the lower level's thousand (virtual_mast_names), so no system name
    shifts. The memory is every level's one rule (device_map_level_masts.virtual_memory): an old row whose ID the rule
    no longer places keeps its old name, so virtual_mast_names asks for it in retired_virtual_masts.csv. RuleError when that old
    name is now another mast's, or an old name is no virtual mast's of a level."""
    now = [dmlm.NamedMast(id=ids[m["mast"]], name=level_masts.mast_key(m["mast"])) for m in vgen]
    try:
        by_level = dmlm.virtual_memory(now, old)
        others = sorted(set(by_level) - {LOWER})
        if others:
            raise RuleError(
                f"the lower level's old mast rows hold virtual system names of level {others[0]}: "
                f"{', '.join(sorted(by_level[others[0]].values()))}"
            )
        memory = by_level.get(LOWER, {})
        return {
            level_masts.user_name(k): v
            for k, v in virtual_mast_names.virtual_system_names([m["name"] for m in now], LOWER, memory).items()
        }
    except MapError as exc:
        raise RuleError(str(exc)) from exc


def mast_node(mast: str, field_row: Mapping[str, str] | None, heads: Sequence[WiredHead]) -> str:
    """The node of a mast row: none on an internal mast; on a wired one its field row's node, or, when that is blank
    (a newly wired mast), the node its wired heads share. RuleError when they name different nodes or none."""
    if not heads:
        return ""
    node = (field_row or {}).get("node")
    if node:
        return node
    nodes = sorted({h["node"] for h in heads})
    if len(nodes) != 1 or not nodes[0]:
        raise RuleError(
            f"wired {mast} has no node and its head rows give {nodes or 'none'}: set the mast's node in "
            f"{devices.FIELD_FILE}"
        )
    return nodes[0]


def head_rows(
    m: LowerLevelMast, mid: str, wired: Mapping[str, WiredHead], where: str
) -> tuple[list[DeviceCells], list[WiredHead]]:
    """The head rows of visible mast `m` (device ID `mid`), top first, and the wired heads among them: a head in
    `wired` takes its address, node, comment and notes from there, the rest are internal; `where` is the mast's
    comment, the comment of a head with no wiring text."""
    rows: list[DeviceCells] = []
    on = []
    for i, user in enumerate(dmlm.head_users(m["mast"], m["heads"])):
        hid = device_ids.head_id(mid, device_ids.head_place(i, m["heads"]))
        w = wired.get(hid)
        if w:
            on.append(w)
        h = w["jmri_name"] if w else internal_head(user)
        rows.append(
            dict(
                level=LOWER_LEVEL,
                cp=m["cp"],
                layer="head",
                role="head",
                id=hid,
                user_name=user,
                system_name=h,
                jmri_name=h,
                node=w["node"] if w else "",
                dcc="",
                comment=w["comment"] if w and WIRING_TEXT.match(w["comment"]) else where,
                trial_name="",
                notes=w["notes"] if w else INTERNAL_HEAD_NOTE,
                **dict.fromkeys(FACTS, ""),
            )
        )
    return rows, on


def device_rows(
    placed: list[LowerLevelMast],
    ids: Mapping[str, str],
    wired: Mapping[str, WiredHead],
    field: Mapping[str, Mapping[str, str]],
    virtual: Mapping[str, str],
) -> list[DeviceCells]:
    """The lower level's mast and head rows, in the device-map form with role and id (devices.master_row makes the
    master's): one mast row per mast of `placed` (generate's and virtual_masts', each with its final name) and one head
    row per head of a visible mast (head_rows), every name its JMRI name; `ids` {mast: device ID} (mast_ids), a head's
    ID its mast's and its place, top first. A mast with a wired head (wired_heads, by ID) is a field signal with the
    node mast_node gives; the rest are internal. `virtual`: {mast: system name} of the hidden masts (virtual_names).
    Masts then heads, each in name order. RuleError on a wired head the rule does not place."""
    masts, heads = [], []
    for m in placed:
        mid = ids[m["mast"]]
        # a hidden buffer-stop mast stands at no switch; its comment names the switch its track leaves (toward), as
        # a head mast's names the switch it stands at
        switch = m["switch"] or (m["toward"] if m["role"] == "hidden" else "")
        where = " | ".join(x for x in (m["cp"], f"Switch {switch}" if switch else "") if x)
        note = f"facing {m['facing']} into {m['protects']}" if m["protects"] else f"facing {m['facing']}, buffer stop"
        if m["role"] == "hidden":
            system, node = virtual[m["mast"]], ""
        else:
            rows, on = head_rows(m, mid, wired, where)
            heads += rows
            system = dmlm.mast_system_name(m["kind"], [r["jmri_name"] for r in rows])
            node = mast_node(m["mast"], field.get(mid), on)
            m["signal_kind"] = "field" if on else "planned"
        masts.append(
            dict(
                level=LOWER_LEVEL,
                cp=m["cp"],
                layer="mast",
                role=m["role"],
                id=mid,
                user_name=m["mast"],
                system_name=system,
                jmri_name=system,
                node=node,
                dcc="",
                comment=where,
                trial_name="",
                notes=note,
                **{
                    **dict.fromkeys(FACTS, ""),
                    "switch": m["switch"],
                    "facing": m["facing"],
                    "protects": m["protects"],
                    "dir": m["dir"],
                },
            )
        )
    lost = sorted(set(wired) - {r["id"] for r in heads})
    if lost:
        raise RuleError(
            f"wiring.csv wires head(s) {', '.join(lost)}, which the rule does not place (its mast is not "
            "placed, or the rule gives it other heads)"
        )
    return sorted(masts, key=lambda r: r["user_name"]) + sorted(heads, key=lambda r: r["user_name"])


def plan_facts(placed: Iterable[LowerLevelMast]) -> dict[tuple[int, str], PlanFacts]:
    """{(level, mast): its plan facts (level_masts.PLAN_FIELDS)} of the masts placed: where the drawing puts each (its
    run, lengths and plan graph edge and node). The signal's name, kind and heads are not facts of their own: they
    follow from the row (level_masts.signal_name, signal_kind, head_count)."""
    return {
        (LOWER, m["mast"]): PlanFacts(
            toward=m["toward"],
            run=m["run"],
            names=level_masts.LIST.join(m["names"]),
            edge_cm=f"{m['edge_cm']:.1f}",
            cm_from_toward=f"{m['cm_from_toward']:.1f}",
            schematic_edge=m["edge"],
            schematic_toward_node=m["node"],
        )
        for m in placed
    }


def check_control_points(gen: Iterable[LowerLevelMast], planned: MastPlan, cp_of: Mapping[str, str]) -> None:
    """RuleError naming the switches a visible mast (`gen`, toward) or a virtual mast of `planned` stands at that
    `cp_of` ({switch: its desk area}) gives no control point."""
    at = {m["toward"] for m in gen} | {m["switch"] for m in planned["virtual"]}
    missing = sorted(at - set(cp_of), key=railroad.natural)
    if missing:
        raise RuleError(f"masts stand at switch(es) {', '.join(missing)}, which no lower level station names")


def mast_number(name: str) -> int:
    """The first number in a mast name, 0 for a Bumper <track> name whose track has none (the callers' name
    tie-break orders those); RuleError on any other name with no number."""
    m = re.search(r"\d+", name)
    if m is None:
        if level_masts.BUMPER_USER.fullmatch(name):
            return 0
        raise RuleError(f"mast {name!r} has no number")
    return int(m.group())
