"""The rules that join the railroad's fact files: each an INVARIANT that Railroad.check runs (hartlib.layout.railroad)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from collections.abc import Callable, Collection, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from . import level_devices, places
from .lcos_routes import lcos_route_problems, main_upper_areas
from .levels import LOWER
from .railroad_facts import (
    LEVEL_NUMBERS,
    LOWER_LEVEL,
    DeviceRow,
    LowerLevelDevice,
    UNIQUE_HARDWARE,
    check_virtual_names,
    device_list,
    master_at,
    natural,
    switch_groups,
    switch_number,
)
from .railroad_layers import RailroadFacts

if TYPE_CHECKING:
    from .railroad_facts import Interlocking

# ---------------------------------------------------------------- the rows of the device master, every level


def _key(r: Mapping[str, str]) -> str:
    """A master row's key as a message names it (hartlib.layout.devices.row_text)."""
    return f"{r['user_name']} (level {r['level']}, {r['layer']})"


def _at(n: int, r: Mapping[str, str], where: str) -> str:
    """A master row as a message names it: its file and key, never a line (the master is two merged files)."""
    return f"{where}: {_key(r)}"


def _obj_at(path: Path, r: LowerLevelDevice | DeviceRow) -> str:
    """A LowerLevelDevice or DeviceRow of the master at `path` as a message names it (railroad_facts.master_at)."""
    return master_at(path, r.user_name, getattr(r, "level", LOWER_LEVEL), r.layer)


Lines = list[tuple[int, Mapping[str, str]]]


def _occupancy_problems(lines: Lines, block_levels: Mapping[str, Lines], where: str) -> list[str]:
    bad = []
    served: defaultdict[str, list[str]] = defaultdict(list)
    for _n, r in lines:
        if r["layer"] == "occupancy":
            for b in device_list(r["blocks"]):
                served[b].append(_key(r))
    for b in sorted(set(block_levels) | set(served)):
        if b not in block_levels:
            bad.append(f"{where}: {', '.join(served[b])}: occupancy of {b}, which is no block row")
        elif len(served[b]) != 1:
            rows_ = ", ".join(_key(r) for _n, r in block_levels[b])
            bad.append(
                f"{where}: {rows_}: block {b} has {len(served[b])} occupancy rows naming it "
                f"({', '.join(served[b]) or 'none'}), not one"
            )
    return bad


def _shared_cell_problems(lines: Lines, shared: set[str], where: str) -> list[str]:
    bad = []
    for col in ("system_name", "user_name", "jmri_name", "dcc"):
        seen: dict[tuple[str, str], str] = {}  # (kind, value) -> the row that has it
        for n, r in lines:
            v = r[col]
            if (
                not v
                or (col == "user_name" and r["layer"] == "block" and v in shared)
                or (col == "dcc" and r["role"] != "turnout")
                or (col == "jmri_name" and r["role"] == "lcc_alias" and r["assignment"] == "virtual")
            ):
                continue  # an LCC alias carries its turnout's address; a virtual one its name
            # one physical device is one row: a turnout, sensor or head's system name is no other such row's
            kind = "hardware" if col == "system_name" and r["layer"] in UNIQUE_HARDWARE else r["layer"]
            key = (kind, v)
            if key in seen:
                bad.append(f"{_at(n, r, where)}: {col} {v!r} is {seen[key]}'s as well")
            seen.setdefault(key, _key(r))
    return bad


def _alias_problems(lines: Lines, where: str) -> list[str]:
    bad = []
    turnouts = {(r["level"], r["dcc"]): r for _n, r in lines if r["role"] == "turnout" and r["dcc"]}
    aliases: defaultdict[tuple[str, str], int] = defaultdict(int)
    for n, r in lines:
        if r["role"] != "lcc_alias":
            continue
        aliases[(r["level"], r["dcc"])] += 1
        t = turnouts.get((r["level"], r["dcc"]))
        if t is None:
            bad.append(f"{_at(n, r, where)}: no level {r['level']} turnout has its DCC address {r['dcc'] or 'none'}")
            continue
        field = r["assignment"] == "field"
        want = (f"DCC {t['user_name']}", f"MTT{r['dcc']}", f"MTT{r['dcc']}" if field else t["jmri_name"])
        if (r["user_name"], r["system_name"], r["jmri_name"]) != want:
            bad.append(
                f"{_at(n, r, where)}: the LCC alias of {t['user_name']} (DCC {r['dcc']}) is user, system and "
                f"jmri name {', '.join(want)} ({'a field device' if field else 'on its turnout'}), not "
                f"{r['user_name']}, {r['system_name']}, {r['jmri_name']}"
            )
    for n, r in lines:
        if r["role"] == "turnout" and aliases[(r["level"], r["dcc"])] != 1:
            bad.append(
                f"{_at(n, r, where)}: {aliases[(r['level'], r['dcc'])]} LCC aliases carry its DCC address "
                f"{r['dcc'] or 'none'}, not one"
            )
    return bad


def device_row_problems(
    lines: Iterable[tuple[int, Mapping[str, str]]],
    helix_blocks: set[str],
    where: str = "the device master",
    helix_file: str = "plan_overrides.json",
) -> list[str]:
    """The rules between the rows of the device master, one for every level, as problems naming the rows. `lines` are
    (line, master row) of every level (outside devices.OUT_OF_MAPS); `helix_blocks` the helix tracks' blocks.
    - every block has exactly one occupancy row naming it, on any level; a block named on more than one level is a
      helix block (one JMRI block from its lower level switch up the helix), and every helix block is;
    - no two rows of one layer share a user name (but a helix block's rows), a system name (a turnout, sensor or head's
      is no other such row's, of any of those layers) or a jmri_name (but a virtual LCC alias, which stands on its
      turnout's); no two turnouts share a DCC address;
    - every turnout has exactly one LCC alias "DCC <its user name>" on its DCC address, MTT<dcc>, bound by its own
      system name when it is a field device and by its turnout's jmri_name when it is virtual (one internal turnout)."""
    lines = list(lines)
    bad: list[str] = []
    block_levels: defaultdict[str, Lines] = defaultdict(list)
    for n, r in lines:
        if r["layer"] == "block":
            block_levels[r["user_name"]].append((n, r))
    shared = {b for b, rs in block_levels.items() if len({r["level"] for _n, r in rs}) > 1}
    if shared != helix_blocks:
        bad.append(
            f"{where}: blocks named on more than one level: {sorted(shared) or 'none'}; exactly the helix "
            f"blocks of {helix_file} ({sorted(helix_blocks)}) are"
        )
    bad += _occupancy_problems(lines, block_levels, where)
    bad += _shared_cell_problems(lines, shared, where)
    return bad + _alias_problems(lines, where)


def master_rows(rr: RailroadFacts) -> list[tuple[int, Mapping[str, str]]]:
    """(line, row as the master's text: MasterRow.cells) of every level's rows of the device master that a device map
    holds (hartlib.layout.devices): not a level-less device, which is on no level's map yet."""
    from . import devices

    return [
        (n, r.cells())
        for n, r in enumerate(devices.load(rr.sources.devices), 2)
        if r.role not in devices.OUT_OF_MAPS and r.level is not None
    ]


# ---------------------------------------------------------------- invariants


@dataclass(frozen=True)
class Problem:
    invariant: str
    message: str

    def __str__(self) -> str:
        return f"{self.invariant}: {self.message}"


@dataclass(frozen=True)
class Invariant:
    name: str
    layer: str  # the latest layer it reads
    run: Callable[[RailroadFacts], list[str]]
    doc: str


INVARIANTS: list[Invariant] = []


Check = Callable[[RailroadFacts], list[str]]


def invariant(name: str, layer: str) -> Callable[[Check], Check]:
    def wrap(fn: Check) -> Check:
        INVARIANTS.append(Invariant(name, layer, fn, (fn.__doc__ or "").strip()))
        return fn

    return wrap


def switch_levels(rr: RailroadFacts) -> dict[str, dict[int, str]]:
    """{switch number: {level: the file that puts it there}} of every level's switches: the lower level's in
    switches.csv, main and upper's in their interlockings and switches.csv (a local switch's area)."""
    out: dict[str, dict[int, str]] = {}
    for n, sw in rr.switches.items():
        out.setdefault(str(n), {})[sw.level] = rr.sources.switches.name
    for s, mu in rr.main_upper_switches.items():
        src = rr.sources.interlockings.name if mu.cp else rr.sources.switches.name
        out.setdefault(s, {})[mu.level] = src
    return out


@invariant("switch-numbers", "inputs")
def _switch_numbers(rr: RailroadFacts) -> list[str]:
    """Switch plate numbers are unique railroad-wide: no number is a switch of two levels (switch_levels); every
    interlocking's switches are switches of its own level; each main and upper interlocking (control point) is named
    "CP <its lowest switch>"; switches.csv has rows for every main and upper switch, each on its switch's level, and
    none for a number that is no main or upper switch."""
    bad = []
    mu, name = rr.main_upper_switches, rr.sources.switches.name
    rows = switch_groups(rr.switch_rows, LEVEL_NUMBERS)
    for n, rs in rows.items():
        sw = mu.get(str(n))
        if sw is None:
            bad.append(f"{name} line {rs[0].line}: Switch {n} is in no main or upper control point and gives no area")
        elif sw.level != rs[0].level:
            bad.append(
                f"{name} line {rs[0].line}: Switch {n} is level {rs[0].level}, its control point "
                f"{sw.cp} level {sw.level}"
            )
    bad += [
        f"Switch {s} ({mu[s].cp}, level {mu[s].level}): no row in {name}"
        for s in sorted(set(mu) - {str(n) for n in rows}, key=natural)
    ]
    levels = switch_levels(rr)
    for s, on in sorted(levels.items(), key=lambda kv: natural(kv[0])):
        if len(on) > 1:
            bad.append(
                f"Switch {s} is a switch of levels " + " and ".join(f"{lv} ({src})" for lv, src in sorted(on.items()))
            )
    for i in rr.interlockings:
        bad += [
            f"{rr.sources.interlockings.name} line {i.line}: level {i.level} interlocking {i.name} lists Switch "
            f"{s}, which is no level {i.level} switch"
            for s in i.switches
            if i.level not in levels.get(s, {})
        ]
    for cp in rr.level_control_points:
        want = places.control_point_name(cp.switches)
        if cp.name != want:
            bad.append(
                f"{rr.sources.interlockings.name} line {cp.line}: {cp.name} is named {want} by its lowest switch"
            )
    return bad


# a packed LCOS address (node * 100 + port) in a lower level system name: the whole name of a turnout, sensor or head
# (M2T408, M2S1301, IH432), or each head inside a mast's (IF$shsm:basic:one-searchlight(IH432))
_PACKED = re.compile(r"(?:M2T|M2S|IH)(\d{3,})")
_MAST_HEAD = re.compile(r"\((IH\d{3,})\)")


def _packed_addresses(r: LowerLevelDevice) -> list[str]:
    if r.layer == "mast":
        return _MAST_HEAD.findall(r.system_name)
    return [r.system_name] if _PACKED.fullmatch(r.system_name) else []


@invariant("lcos-nodes", "inputs")
def _lcos_nodes(rr: RailroadFacts) -> list[str]:
    """Every area a main or upper switch is in has a main or upper LCOS node to put it on; every lower level node (the
    node of a lower level turnout's, sensor's, head's or mast head's packed address in its system_name, the device
    master) is a lower level row of the node file and is the row's own node column; and no main or upper row is a lower
    level node."""
    pool = main_upper_areas(rr.lcos_nodes)
    bad = [
        f"no main or upper node in {rr.sources.lcos_nodes.name} for {area} (switches "
        f"{', '.join(sorted((s for s, sw in rr.main_upper_switches.items() if sw.area == area), key=natural))})"
        for area in sorted({sw.area for sw in rr.main_upper_switches.values()} - pool)
    ]
    lower_level_nodes: dict[int, str] = {}
    wired: set[int] = set()  # LCOS turnouts and sensors; an IH number may be a panel lamp's (IH9990), on no node
    for r in rr.lower_level_devices.rows:
        for address in _packed_addresses(r):
            m = _PACKED.fullmatch(address)
            assert m is not None, address  # _packed_addresses gives only addresses _PACKED matches
            node = int(m.group(1)) // 100
            lower_level_nodes.setdefault(node, f"{r.layer} {r.user_name} ({address})")
            if address.startswith("M2"):
                wired.add(node)
            if r.node and r.node != str(node):
                bad.append(
                    f"{_obj_at(rr.sources.devices, r)}: {r.layer} {r.user_name} is on node {r.node}, but its address "
                    f"{address} is node {node}'s"
                )
    bad += lcos_route_problems(rr.lcos_nodes, rr.sources.lcos_nodes.name)
    level_of = {n.node: n for n in rr.lcos_nodes}
    for node, what in sorted(lower_level_nodes.items()):
        n = level_of.get(node)
        if n is None:
            if node in wired:
                bad.append(f"lower level node {node} ({what}) is not in {rr.sources.lcos_nodes.name}")
        elif n.level != LOWER:
            bad.append(
                f"{rr.sources.lcos_nodes.name} line {n.line}: node {node} is level {n.level}, but it is "
                f"the lower level's ({what})"
            )
    return bad


@invariant("staging-devices", "inputs")
def _lower_level_devices(rr: RailroadFacts) -> list[str]:
    """The lower level's rows of the device master resolve: every lower level switch has a turnout row with a system
    name and a DCC address; no two lower level turnouts share a DCC address; and no two lower level turnouts, feedback
    sensors, occupancy sensors or heads share a system name."""
    sd, name = rr.lower_level_devices, rr.sources.devices.name
    bad = []
    for n, sw in rr.switches.items():
        if not sw.hardware or not sw.dcc:
            bad.append(f"Switch {n} (switches.csv): {name} has no lower level turnout row with a system_name and dcc")
    dcc: dict[str, LowerLevelDevice] = {}
    system: dict[tuple[str, str], LowerLevelDevice] = {}
    for r in sd.rows:
        if r.layer == "turnout" and r.role == "turnout" and r.dcc:
            if r.dcc in dcc:
                bad.append(
                    f"{name}: {dcc[r.dcc].user_name} and {r.user_name} (level 1, turnout): DCC {r.dcc} is "
                    f"{dcc[r.dcc].user_name} and {r.user_name}"
                )
            dcc.setdefault(r.dcc, r)
        if r.layer in UNIQUE_HARDWARE and r.system_name:
            key = (r.layer, r.system_name)
            if key in system:
                bad.append(
                    f"{name}: {system[key].user_name} and {r.user_name} (level 1, {r.layer}): {r.layer}s "
                    f"{system[key].user_name} and {r.user_name} are both {r.system_name}"
                )
            system.setdefault(key, r)
    return bad


@invariant("staging-blocks", "inputs")
def _lower_level_blocks(rr: RailroadFacts) -> list[str]:
    """Every block a lower level switch leg (switches.csv) or a block length (block_lengths.csv, and the measured rows
    beside it) names is a block row of the device master (the masts' blocks are the masts invariant's: masts.csv is a later layer)."""
    blocks = rr.lower_level_devices.names("block")
    bad = []
    for sw in rr.switches.values():
        for leg in sw.legs:
            for what, b in (("OS block", leg.os_block), ("closed leg", leg.closed), ("thrown leg", leg.thrown)):
                if b not in blocks:
                    bad.append(
                        f"Switch {sw.number} (switches.csv): {what} {b} is no lower level block row of the device "
                        "master"
                    )
    # block_lengths.csv holds every level's JMRI blocks: the lower level's blocks and main and upper's
    # block rows of the device master, their parts among them (a main or upper part is a JMRI block of its own on its OS
    # block's sensor). Each row is keyed by its block's level and id, and
    # each measured row names a row of it (ADR-039 lane L8)
    from hartlib.layout import block_lengths
    from hartlib.layout.railroad_facts import FactsError

    try:
        block_lengths.plan_blocks(rr.sources.block_lengths, rr.sources.devices)
        block_lengths.read_measured(plan=rr.sources.block_lengths)
    except FactsError as exc:
        bad += str(exc).split("; ")
    return bad


@invariant("plan-overrides", "inputs")
def _plan_overrides(rr: RailroadFacts) -> list[str]:
    """plan_overrides.json's main_upper section renames plan switches to main and upper switches only, every main and
    upper switch is named by it, and each `move` edit names a plan switch the relabel renames."""
    po, mu = rr.plan_overrides, rr.main_upper_switches
    targets = {switch_number(v): k for k, v in po.relabel.items()}
    bad = [
        f"{po.name}: relabel {old!r} -> {new!r}: {switch_number(new)} is no main or upper switch"
        for old, new in po.relabel.items()
        if switch_number(new) not in mu
    ]
    bad += [
        f"Switch {s} ({mu[s].cp or 'local'}): no plan switch is relabelled to it in {po.name}"
        for s in sorted(set(mu) - set(targets), key=natural)
    ]
    bad += [
        f"{po.name}: move edit names {e.get('switch')!r}, which the relabel does not rename"
        for e in po.edits
        if e["op"] == "move" and e.get("switch") not in po.relabel
    ]
    return bad


@invariant("hands", "hands")
def _hands(rr: RailroadFacts) -> list[str]:
    """Each hand label of switches.csv is a main or upper switch the plan's relabel names (a crossover half by its label)."""
    targets = set(rr.plan_overrides.relabel.values())
    return [
        f"{rr.sources.switches.name} line {h.line}: {label} is no label the plan's relabel gives"
        for label, h in rr.hands.items()
        if label not in targets and label + "*" not in targets
    ] + [
        f"{rr.sources.switches.name} line {h.line}: {label} is no main or upper switch"
        for label, h in rr.hands.items()
        if switch_number(label) not in rr.main_upper_switches
    ]


@invariant("device-map", "device_map")
def _device_map(rr: RailroadFacts) -> list[str]:
    """The device map's turnouts are exactly the main and upper switches, on their own level and control point; its
    virtual names follow hartlib.layout.level_devices (check_virtual_names); its nodes are the level's LCOS nodes; and the
    rows of every level hold to each other (device_row_problems: one occupancy row per block, names, DCC addresses
    and system names given once, every turnout's one LCC alias), before tables.xml is built."""
    dm, mu, name = rr.device_map, rr.main_upper_switches, rr.sources.devices.name
    # a virtual name stays the generated one when the owner renames a device, so a device the
    # owner named is held to its virtual name's form only, and a field one (assignment field: a swap, ADR-028,
    # by the row's column) to none; a turnout to its ID's switch number
    from . import devices

    field = {
        (int(level), i): r
        for (level, i), r in devices.field_index(rr.sources.devices).items()
        if level in level_devices.LEVELS
    }
    bad = list(check_virtual_names(dm.rows, owner_named={k for k, r in field.items() if r.get("user_name")}))
    bad += device_row_problems(
        master_rows(rr), {h.block for h in rr.helix_tracks.values()}, name, rr.sources.plan_overrides.name
    )
    turnouts = dm.turnouts
    for s in sorted(set(mu) | set(turnouts), key=natural):
        r, sw = turnouts.get(s), mu.get(s)
        if r is None:
            assert sw is not None  # s is in mu or in turnouts
            bad.append(f"Switch {s} ({sw.cp or 'local'}, level {sw.level}): no turnout row in {name}")
            continue
        if sw is None:
            bad.append(
                f"{_obj_at(rr.sources.devices, r)}: Switch {s} is in no control point and not a local switch (an area) in "
                f"{rr.sources.switches.name}"
            )
            continue
        if (r.level, r.cp) != (sw.level, sw.cp):
            bad.append(
                f"{_obj_at(rr.sources.devices, r)}: Switch {s} is level {r.level} {r.cp or 'local'}, the control points "
                f"say level {sw.level} {sw.cp or 'local'}"
            )
    nodes = {n.node: n for n in rr.lcos_nodes if n.level != LOWER}  # its nodes are as built: none is the map's
    # a helix block runs from the lower level up to main or upper: its detector may be on either of their nodes
    # (both helix tracks on helix node 31)
    helix = {b for h in rr.helix_tracks.values() for b in (h.block, level_devices.occupancy_user(h.block))}
    # a main or upper mast, head or detector may be on the other level's node of its zone (the owner's zone rule in
    # docs/wiring/README.md: "a head may go on any node of its zone"); its zone is its control point's area
    zone = {sw.cp: sw.area for sw in mu.values() if sw.cp}

    def elsewhere(r: DeviceRow) -> bool:
        node = nodes[int(r.node)]
        if node.level == r.level or r.user_name in helix:
            return False
        return zone.get(r.cp) != node.area

    for r in dm.rows:
        if r.node and (not r.node.isdigit() or int(r.node) not in nodes or elsewhere(r)):
            bad.append(
                f"{_obj_at(rr.sources.devices, r)}: {r.layer} {r.user_name} is on node {r.node}, no level {r.level} node "
                f"of {rr.sources.lcos_nodes.name}"
            )
    return bad


@invariant("name-clash", "device_map")
def _name_clash(rr: RailroadFacts) -> list[str]:
    """No lower level row of the device master uses a name the device map gives a main or upper device of the same
    layer. A helix block (Track <plan name>) is one block from the lower level up the helix, so its lower level row
    names the device map's block too."""
    dm = {(r.layer, r.user_name): r for r in rr.device_map.rows}
    helix = {h.block for h in rr.helix_tracks.values()}
    out = []
    for r in rr.lower_level_devices.rows:
        hit = dm.get((r.layer, r.user_name))
        if hit is not None and not (r.layer == "block" and r.user_name in helix):
            out.append(
                f"{_obj_at(rr.sources.devices, r)}: lower level {r.layer} {r.user_name} is level {hit.level} "
                f"{r.layer} {hit.user_name} as well"
            )
    return out


@invariant("masts", "masts")
def _masts(rr: RailroadFacts) -> list[str]:
    """Every masts.csv row is a mast of the device rows of its level, its blocks theirs. The rows of the level
    the lower level device rows hold: a mast row of theirs, facing and protecting their block rows. The rows
    of the levels the device map holds (main and upper): each a device map mast of the same control point, on its
    virtual and planned names; its switch is in that control point (an APB intermediate has no switch; a spur's exit
    dwarf at a local switch has no control point, ADR-024); its facing and protected blocks are device map blocks;
    and every device map mast has a row. A virtual mast (a destination at a buffer stop) stands at no switch,
    protects nothing, and its control point is its track's switch's, if any. A main or upper part (a link inside an
    OS block, the device master part_of) is a JMRI block of its own, so a mast may face or protect it,
    as Signal Mast Logic discovery does."""
    name = rr.sources.masts.name
    lower_level = {int(LOWER_LEVEL)}  # the level the lower level rows (rr.lower_level_devices) are
    st_blocks, st_masts = rr.lower_level_devices.names("block"), rr.lower_level_devices.names("mast")
    bad = []
    for r in (r for r in rr.masts if r["level"] in lower_level):
        where = f"{name}: {r['mast']}"
        if r["mast"] not in st_masts:
            bad.append(f"{where}: no level {r['level']} mast row {r['mast']} in the device master")
        bad += [
            f"{where}: block {b} is no level {r['level']} block row of the device master"
            for b in (r["facing"], *(x for x in r["protects"].split(";") if x))
            if b not in st_blocks
        ]
    return bad + _device_map_masts(rr)


def _device_map_masts(rr: RailroadFacts) -> list[str]:
    """The masts invariant's rows of the levels the device map holds (main and upper)."""
    from hartlib.layout import devices

    dm, name = rr.device_map, rr.sources.masts.name
    levels = {r.level for r in dm.rows}
    masts = dm.by_user("mast")
    blocks = set(dm.blocks) | {
        r["user_name"] for _line, r in devices.part_lines(tuple(map(str, sorted(levels))), rr.sources.devices)
    }
    cps = {cp.name: cp for cp in rr.level_control_points}
    bad, seen = [], set()
    for r in (r for r in rr.masts if r["level"] in levels):
        seen.add(r["mast"])
        m = masts.get(r["mast"])
        if m is None:
            bad.append(f"{name}: {r['mast']} is no mast of the device map")
            continue
        if (r["cp"], r["system_name"], r["device_system_name"]) != (m.cp, m.jmri_name, m.system_name):
            bad.append(
                f"{name}: {r['mast']} is {r['cp']} {r['system_name']} on {r['device_system_name']}; the "
                f"device map says {m.cp} {m.jmri_name} on {m.system_name}"
            )
        if r["system_name"].startswith("IF$vsm:"):
            bad += _virtual_mast_problems(r, name, cps, blocks)
            continue
        bad += _mast_place_problems(rr, r, cps)
        bad += [
            f"{name}: {r['mast']} {what} {b}, which is no device map block"
            for what, b in (("faces", r["facing"]), ("protects", r["protects"]))
            if b not in blocks
        ]
    bad += [f"{name}: device map mast {m} has no row" for m in sorted(set(masts) - seen, key=natural)]
    return bad


def _virtual_mast_problems(r: dict, name: str, cps: Collection[str], blocks: Collection[str]) -> list[str]:
    bad = []
    if r["switch"] or r["protects"]:
        bad.append(f"{name}: virtual {r['mast']} stands at a switch or protects a block; it stands at a buffer stop")
    if r["cp"] and r["cp"] not in cps:
        bad.append(f"{name}: virtual {r['mast']} names control point {r['cp']!r}, which is none")
    if r["facing"] not in blocks:
        bad.append(f"{name}: virtual {r['mast']} faces {r['facing']}, which is no device map block")
    return bad


def _mast_place_problems(rr: RailroadFacts, r: dict, cps: Mapping[str, Interlocking]) -> list[str]:
    name = rr.sources.masts.name
    if not r["switch"]:
        if r["cp"] not in cps:  # an APB intermediate: between two track blocks, in its track's CP
            return [f"{name}: {r['mast']} (an intermediate) names control point {r['cp']!r}, which is none"]
    elif not r["cp"]:
        if r["switch"] not in rr.main_upper_switches:
            return [f"{name}: {r['mast']} names Switch {r['switch']}, which is on neither level"]
        if rr.main_upper_switches[r["switch"]].cp:
            return [
                f"{name}: {r['mast']} has no control point, but Switch {r['switch']} is in "
                f"{rr.main_upper_switches[r['switch']].cp}"
            ]
    elif r["switch"] not in (cps[r["cp"]].switches if r["cp"] in cps else ()):
        return [f"{name}: {r['mast']} protects Switch {r['switch']}, which is not in {r['cp']}"]
    return []


@invariant("tables", "tables")
def _tables(rr: RailroadFacts) -> list[str]:
    """tables.xml holds the fact files' devices: every lower level switch's turnout and the blocks of its legs
    (switches.csv), and every mast of masts.csv on the system name the file gives it. The rows of the device master, every level's, are held to their beans by
    jmri/build/schematic/check_device_master.py (check_tables)."""
    t, bad = rr.tables, []
    for sw in rr.switches.values():
        if sw.turnout not in t.turnouts:
            bad.append(f"Switch {sw.number} (switches.csv): no turnout {sw.turnout} in tables.xml")
        bad += [
            f"Switch {sw.number} (switches.csv): no block {b} in tables.xml"
            for leg in sw.legs
            for b in (leg.os_block, leg.closed, leg.thrown)
            if b not in t.blocks
        ]
    masts = [(rr.sources.masts.name, r["mast"], r["system_name"]) for r in rr.masts]
    for name, mast, system in masts:
        if not system:
            bad.append(f"{name}: {mast} has no system name")
        elif t.masts.get(mast) != system:
            bad.append(f"{name}: {mast}: tables.xml has {t.masts.get(mast) or 'no such mast'}, the file says {system}")
    return bad
