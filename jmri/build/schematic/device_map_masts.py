"""Staging's mast and head rows of the device master, from the one mast process (mast_plan.plan), for
build_device_map.py, so one writer makes every level's mast and head rows. build_masts.py reads the same plan
(staging_masts) for the plan facts it writes to masts.csv.

The rule (ADR-024): home masts, running track and exit dwarfs by rule, intermediates and virtual
masts only as destinations, over staging's interlockings (interlockings.csv, level 1: Brick 1, 3; Plane 5; Barn 7; East
End 23, 31, 33; Princess 35, 37, 39) and its block layer, read from the block rows build_device_map.py makes in the
same run (not from its last output) with block_lengths.csv. A mast's cp names the control point of its switch (the
stations the drawings group by). One anchor rule on every level:
- a home mast stands at its switch's leg when the block boundary is there (a turnout mast), else on the anchor where
  the switch's own OS block ends (an anchor mast, no switch). Main and upper's OS blocks end at their switches, so
  every home mast there is a turnout mast;
- intermediates carry no line code on staging (prototype numbering: MP 6.7 gives Mast 67 west and Mast 68 east).

Every device is keyed by its ID (hartlib.layout.device_ids), never by its name: a home mast by the switch label, leg and way
it looks (a staging crossover half's by its OS block's half too: mast:7:A-13C:B:east), an intermediate or hidden mast
by the block it faces, a head by its mast's ID and place. The owner's cells (devices_field.csv) are found by ID: a
mast's user_name (the owner's name wins: its heads take it, and so their internal names; staging's 6L and 8R pairs
keep their names so), a wired mast's node, a wired head's notes. A wired head is a level 1 head row of wiring.csv,
by its ID (the physical wiring source; today one: Head 6LB on IH432, Switch 5): its address, node and wiring text
(its JMRI comment, hartlib.layout.tables_build) come from there, its notes from its field row, else wiring.csv's, else
"wired". A field head row must be a wired head. The build stops on a wired head the rule does not place (its mast is
not placed, or the rule gives that mast other heads), and on a wired head's node that is not staging's.

Heads are internal, from the mast's name and level (level_masts.head_name: the level's prefix is data,
level_masts.HEAD_PREFIXES: IH:HART:C1:<n><L|R>[A|B][_Top|_Bottom] on staging, C3 on main and upper), so nothing
unwired reaches MQTT: signal_coordinator.py publishes only IH and digits.

Virtual masts (IF$vsm, hidden, one-low) only where a visible mast's route reaches a buffer stop first (mast_plan,
ADR-024): staging's 4LA, 4LB, 10LA, 10LB and 12L. Each keeps the system name its row had, by its ID; a new
one takes the next ordinal of its level's thousand (mast_plan.virtual_system_names); a dropped one's ordinal stays in
retired_virtual_masts.csv. The ordinals are the builder's one read-back of its own output (devices.allocated_names).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import device_map_level_masts as dmlm
import mast_plan
from map_error import MapError
import publish_draft as pd
import staging_device_map as sdm
from device_map_level_masts import head_users, mast_system_name
from device_map_mast_place import (  # noqa: F401  the placement rule; re-exported
    VIRTUAL_KIND,
    generate,
    home_entry,
    intermediate_entry,
    levels,
    plan,
    plan_edge,
    run_seqs,
    run_strands,
    virtual_masts,
    with_lengths,
)
from device_map_mast_records import (  # noqa: F401  the mast records; re-exported
    BlockNames,
    DeviceCells,
    MissingLengths,
    PlanFacts,
    Role,
    RuleError,
    Seqs,
    SolvedSheet,
    StagingLayer,
    StagingMast,
    StagingMasts,
    WiredHead,
)
from device_map_records import OldVirtual
from hartlib.layout import device_ids, devices, level_masts
from hartlib.layout import railroad
from hartlib.layout import wiring
from mast_plan import MastPlan
from plan_bands import Band, Bands
from plan_tracks import Joined, Runs

WRITER = "build_device_map.py"  # the one writer of every level's mast and head rows
LEVEL = sdm.LEVEL  # staging
STATIONS = sdm.STATIONS
INTERLOCKINGS = pd.DATA / "interlockings.csv"  # the signal rule's control points, every level
FACTS = railroad.DEVICE_FACTS  # the device map's fact columns; a mast row fills switch, facing, protects, dir
WIRED_HEAD = level_masts.WIRED_HEAD  # an LCOS head: signal_coordinator.py publishes IH and digits to MQTT
# the note of a head on its internal name (no field head drives it)
INTERNAL_HEAD_NOTE = "internal, not wired"
WIRING_TEXT = devices._NODE_TEXT  # a wired head's comment is its wiring (Node: ...), as the master tells it
LAYERS = ("mast", "head")


def internal_head(user: str, level: int = LEVEL) -> str:
    """The internal system name of a head from its user name and level (level_masts.head_name, the level's prefix
    from HEAD_PREFIXES): "Head 24RA Top" on staging -> IH:HART:C1:24RA_Top. RuleError on a user name that is not
    Head <key>[ Top| Bottom]."""
    try:
        return level_masts.head_name(user, level)
    except ValueError as exc:
        raise RuleError(str(exc)) from exc


def field_by_id(files: devices.Files) -> dict[str, dict]:
    """{id: field row} of staging's mast and head rows in devices_field.csv (the owner's cells), from the field file
    alone, by ID."""
    return {
        f["id"]: dict(f)
        for f in devices.field_index(files).values()
        if f["level"] == str(LEVEL) and f["layer"] in LAYERS
    }


def wired_heads(
    field: Mapping[str, Mapping[str, str]], path: Path | None = None, files: devices.Files | None = None
) -> dict[str, WiredHead]:
    """{head id: its wired values} of wiring.csv's level 1 head rows (`path`, default the committed file), the
    physical wiring source: system_name and jmri_name (the address), node and comment (its wiring text) from there,
    notes from the head's field row (`field`, field_by_id), else wiring.csv's, else "wired". RuleError on a wired
    head on a node that is not staging's, a wiring.csv row that is no head of a staging mast, or a field head row
    wiring.csv does not list."""
    try:
        heads = [w for w in wiring.read(path, levels=(1,), files=files) if w.level == LEVEL and w.kind == "head"]
        import device_map_inputs as dmi

        nodes = dmi.staging_nodes()
    except (railroad.FactsError, MapError) as exc:
        raise RuleError(str(exc)) from exc
    bad = [
        f"{wiring.PATH.name} line {w.line}: {w.device} is on node {w.node}, no staging node "
        f"({', '.join(map(str, sorted(nodes)))})"
        for w in heads
        if w.node not in nodes
    ]
    out: dict[str, WiredHead] = {}
    for w in heads:
        if not w.mast.startswith("Mast ") or not w.place:
            bad.append(f"{wiring.PATH.name} line {w.line}: {w.id!r} is no head of a staging mast")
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


def block_cm(rows: Iterable[Mapping[str, str]], path: Path | None = None) -> dict[str, float]:
    """{block: cm} of the plan lengths in block_lengths.csv (`path`, default the repo's; hartlib.layout.block_lengths), each
    found by its (level, id) and named by its row in `rows` (the master's rows as the builder writes them), not by
    the device master the last run wrote."""
    from hartlib.layout import block_lengths

    plan = block_lengths.read_plan(path or block_lengths.PLAN)
    by_id = {(b.level, b.id): b.plan_in * 2.54 for b in plan.values()}
    return {
        r["user_name"]: by_id[(r["level"], r["id"])]
        for r in rows
        if r["level"] == str(LEVEL) and r["layer"] == "block" and (r["level"], r["id"]) in by_id
    }


def interlockings(switches: set[str], path: Path = INTERLOCKINGS) -> dict[str, str]:
    """{switch: interlocking} of staging's interlockings (interlockings.csv, level 1; hartlib.layout.railroad
    .read_interlockings checks the whole file). Stops on a switch that is not a staging switch."""
    try:
        rows = railroad.read_interlockings(path, (1,))
    except railroad.FactsError as exc:
        raise RuleError(str(exc)) from exc
    out: dict[str, str] = {}
    bad: list[str] = []
    for r in rows:
        for s in r.switches:
            if s not in switches:
                bad.append(f"{r.name}: switch {s} is no staging switch")
            out[s] = r.name
    if bad:
        raise RuleError(f"{path.name}: " + "; ".join(bad))
    return out


def no_train_tracks(path: Path = INTERLOCKINGS) -> frozenset[frozenset[str]]:
    """The tracks inside staging's interlockings that the owner says hold no train, by their switch pairs
    (interlockings.csv's no_train, hartlib.layout.railroad.no_train_pairs)."""
    try:
        return railroad.no_train_pairs(railroad.read_interlockings(path, (1,)))
    except railroad.FactsError as exc:
        raise RuleError(str(exc)) from exc


def mast_ids(band: Band, placed: Sequence[StagingMast], block_ids: Mapping[str, str]) -> list[str]:
    """The device ID of each mast of `placed` (generate's and virtual_masts', in order; hartlib.layout.device_ids): a home
    mast's by the label of the switch node it stands at, its leg and the way it looks (an anchor mast too: the plan
    puts it at that leg), at a single crossover's half with the half its OS block's ID gives (mast:7:A-13C:B:east:
    both halves carry the label 7); an intermediate's or a hidden mast's by the device ID of the block it faces
    (`block_ids`: {block user name: device ID} of staging's block rows) and the way it looks. RuleError on a facing
    block with no ID, or two masts with one ID."""
    halves = {n: ident.split(":", 2)[2] for n, (_ph, ident) in sdm.os_keys(band).items() if ident.count(":") == 2}
    out: list[str] = []
    bad: list[str] = []
    for m in placed:
        try:
            if m["role"] == "home":
                label = sdm.lc.bare(band["nodes"][m["node"]].get("label"))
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
        bad.append(f"{m['mast']} faces {m['facing']}, which has no staging block row with a device ID")
    twice = sorted({i for i in out if i and out.count(i) > 1})
    bad += [f"two masts have device ID {i}" for i in twice]
    if bad:
        raise RuleError("; ".join(bad))
    return out


def owner_names(placed: Sequence[StagingMast], ids: Sequence[str], field: Mapping[str, Mapping[str, str]]) -> None:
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


def virtual_names(
    vgen: Sequence[StagingMast], ids: Mapping[str, str], old_rows: Iterable[Mapping[str, str]]
) -> dict[str, str]:
    """{mast: system name} of the virtual masts: each keeps the system name its row had by its ID (a
    VirtualSignalMast's ordinal, $1001 ...; `old_rows`: staging's mast rows as last written, allocated_names), and a
    new one takes the next ordinal of staging's thousand (mast_plan.virtual_system_names), so no system name shifts.
    The memory is every level's one rule (device_map_level_masts.virtual_memory): an old row whose ID the rule no
    longer places keeps its old name, so mast_plan asks for it in retired_virtual_masts.csv. RuleError when that old
    name is now another mast's, or an old name is no virtual mast's of a level."""
    old = {
        r["id"]: OldVirtual(r["user_name"], r["system_name"])
        for r in old_rows
        if r["layer"] == "mast" and level_masts.virtual_ordinal(r["system_name"])
    }
    now = [dmlm.NamedMast(id=ids[m["mast"]], name=level_masts.mast_key(m["mast"])) for m in vgen]
    try:
        by_level = dmlm.virtual_memory(now, old)
        others = sorted(set(by_level) - {LEVEL})
        if others:
            raise RuleError(
                f"staging's old mast rows hold virtual system names of level {others[0]}: "
                f"{', '.join(sorted(by_level[others[0]].values()))}"
            )
        memory = by_level.get(LEVEL, {})
        return {
            level_masts.user_name(k): v
            for k, v in mast_plan.virtual_system_names([m["name"] for m in now], LEVEL, memory).items()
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
    m: StagingMast, mid: str, wired: Mapping[str, WiredHead], where: str
) -> tuple[list[DeviceCells], list[WiredHead]]:
    """The head rows of visible mast `m` (device ID `mid`), top first, and the wired heads among them: a head in
    `wired` takes its address, node, comment and notes from there, the rest are internal; `where` is the mast's
    comment, the comment of a head with no wiring text."""
    rows: list[DeviceCells] = []
    on = []
    for i, user in enumerate(head_users(m["mast"], m["heads"])):
        hid = device_ids.head_id(mid, device_ids.head_place(i, m["heads"]))
        w = wired.get(hid)
        if w:
            on.append(w)
        h = w["jmri_name"] if w else internal_head(user)
        rows.append(
            dict(
                level=str(LEVEL),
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
    placed: list[StagingMast],
    ids: Mapping[str, str],
    wired: Mapping[str, WiredHead],
    field: Mapping[str, Mapping[str, str]],
    virtual: Mapping[str, str],
) -> list[DeviceCells]:
    """Staging's mast and head rows, in the device-map form with role and id (devices.master_row makes the master's):
    one mast row per mast of `placed` (generate's and virtual_masts', each with its final name) and one head row per
    head of a visible mast (head_rows), every name its JMRI name; `ids` {mast: device ID} (mast_ids), a head's ID its
    mast's and its place, top first. A mast with a wired head (wired_heads, by ID) is a field signal with the node
    mast_node gives; the rest are internal. `virtual`: {mast: system name} of the hidden masts (virtual_names). Masts
    then heads, each in name order. RuleError on a wired head the rule does not place."""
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
            system = mast_system_name(m["kind"], [r["jmri_name"] for r in rows])
            node = mast_node(m["mast"], field.get(mid), on)
            m["signal_kind"] = "field" if on else "planned"
        masts.append(
            dict(
                level=str(LEVEL),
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


def plan_facts(placed: Iterable[StagingMast]) -> dict[tuple[int, str], PlanFacts]:
    """{(level, mast): its plan facts (level_masts.PLAN_FIELDS)} of the masts placed: where the drawing puts each (its
    run, lengths and plan graph edge and node). The signal's name, kind and heads are not facts of their own: they
    follow from the row (level_masts.signal_name, signal_kind, head_count)."""
    return {
        (LEVEL, m["mast"]): PlanFacts(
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


def check_control_points(gen: Iterable[StagingMast], planned: MastPlan, cp_of: Mapping[str, str]) -> None:
    """RuleError naming the switches a visible mast (`gen`, toward) or a virtual mast of `planned` stands at that
    `cp_of` ({switch: control point}, staging_device_map.switch_areas) gives no control point."""
    at = {m["toward"] for m in gen} | {m["switch"] for m in planned["virtual"]}
    missing = sorted(at - set(cp_of), key=railroad.natural)
    if missing:
        raise RuleError(f"masts stand at switch(es) {', '.join(missing)}, which no staging station names")


def mast_number(name: str) -> int:
    """The first number in a mast name, 0 for a Bumper <track> name whose track has none (the callers' name
    tie-break orders those); RuleError on any other name with no number."""
    m = re.search(r"\d+", name)
    if m is None:
        if level_masts.BUMPER_USER.fullmatch(name):
            return 0
        raise RuleError(f"mast {name!r} has no number")
    return int(m.group())


def staging_masts(
    bands: Bands, joined: Joined, runs: Runs, rows: Sequence[Mapping[str, str]], files: devices.Files
) -> StagingMasts:
    """Staging's masts by the rule over `rows` (the device master's rows as the builder writes them: its block layer,
    parts and block IDs; `bands`, `joined`, `runs` the solved sheet) and `files`' field file and its last generated
    rows (the virtual ordinals): {"placed": generate's and virtual_masts' masts, final names, in the rule's order,
    "rows": their mast and head rows (device_rows, role and id set), "facts": plan_facts}."""
    with pd.cache_on():
        band, _opts, _core = sdm.staging_band()
    names = sdm.load(band, sdm.LoadOptions(master_rows=rows, with_masts=False, turnout_idents=False, with_normal=False))
    cp_of = sdm.switch_areas(STATIONS)
    locks = interlockings(set(cp_of))
    field = field_by_id(files)
    wired = wired_heads(field, files=files)
    cm = block_cm(rows)
    missing = sorted({b for v in names["blocks"].values() for b in v} - set(cm))
    if missing:
        raise MissingLengths(
            f"block_lengths.csv has no plan length for {missing}: the masts are not placed again "
            "until it does (python3 jmri/build/schematic/plan_lengths.py)"
        )
    parts = sdm.staging_parts(rows=rows)
    stored = sdm.staging_names(band, pd.DATA)  # the name store's of the folder solved from, by each strand's ID
    layer = StagingLayer(band, names, cm, parts, stored)
    planned = plan(SolvedSheet(bands, joined, runs), layer, locks, no_train_tracks())
    gen = generate(layer, planned)
    check_control_points(gen, planned, cp_of)
    for m in gen:  # the cp column names the control point (the drawings') of the mast's switch
        m["cp"] = cp_of[m["toward"]]
    vgen = virtual_masts(band, planned, cp_of, stored)
    placed = gen + vgen
    block_ids = {r["user_name"]: r["id"] for r in rows if r["level"] == str(LEVEL) and r["layer"] == "block"}
    idents = mast_ids(band, placed, block_ids)
    owner_names(placed, idents, field)
    ids = {m["mast"]: i for m, i in zip(placed, idents)}
    old = [dict(r) for r in devices.allocated_names((str(LEVEL),), "mast", files=files).values()]
    made = device_rows(placed, ids, wired, field, virtual_names(vgen, ids, old))
    taken = [r["system_name"] for r in made if r["layer"] == "mast"]
    if len(set(taken)) != len(taken):
        raise RuleError(f"two masts share a system name: {sorted({x for x in taken if taken.count(x) > 1})}")
    placed.sort(key=lambda m: (mast_number(m["mast"]), m["mast"]))
    return StagingMasts(placed=placed, rows=made, facts=plan_facts(placed))
