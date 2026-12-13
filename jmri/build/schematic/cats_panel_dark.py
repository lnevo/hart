"""cats_panel.py's dark and unbound blocks on main and upper (levels 2 and 3): each desk block's device map name,
MAIN_UPPER_DISCIPLINE, its virtual occupancy sensor and its planned detector (dark_bindings), and the report of the
device map blocks with no block of their own on the desk (inside_os). Names come from cats_panel_naming.py."""

from collections import defaultdict
from collections.abc import Collection, Mapping
from types import ModuleType
from typing import NamedTuple, NotRequired, Protocol, TypedDict

import plan_bands

from cats_panel_facts import DEVICE_MAP, CatsPanelError, Facts
from cats_panel_shapes import (
    LEVEL_SENSOR_PREFIX,
    MAIN_UPPER_DISCIPLINE,
    STAGING_SENSOR_PREFIX,
    block_entry,
    level_band,
    level_bands,
    occupancy_spec,
)
from cats_panel_bound import Bands, BlockBinding, BlockKey, IoSpec
from cats_panel_naming import (
    _band_of,
    device_name,
    drawn_keys,
    part_blocks,
    placeholder,
    plan_edge,
    xover_corners,
)


class DeskPanel(Protocol):
    """What the bindings read of the plugin's CATS panel (cats.panel): its desk block keys, a union-find over them
    (find: a key's root) and each root's panel name."""

    blocks: Collection[BlockKey]
    names: Mapping[BlockKey, str]

    def find(self, key: BlockKey) -> BlockKey: ...


class Unbound(TypedDict):
    """A device map block with no block of its own on the desk (dark_bindings' report): why, and its planned
    detector's user name when it has one."""

    why: str
    detector: NotRequired[str]


class DarkBindings(NamedTuple):
    """dark_bindings' result: the main and upper block bindings, the log lines, the report of blocks with no desk
    block of their own, and the staging keys of the helix blocks bound here."""

    bindings: dict[str, BlockBinding]
    log: list[str]
    report: dict[str, Unbound]
    joined: set[BlockKey]


class LevelDesk(NamedTuple):
    bands: Bands
    cats: ModuleType
    P: DeskPanel
    F: Facts
    bound_bi: int


class DeskBlock(NamedTuple):
    panel_name: str
    keys: list[BlockKey]
    dark: list[BlockKey]


class HelixNames(NamedTuple):
    tracks: Mapping[str, Mapping[str, str]]
    stored: Mapping[str, str]


def spec(system: str, user: str) -> dict[str, IoSpec]:
    """The IOSPECs a block bound to sensor `system` (user name `user`) takes, as staging's (occupancy_spec):
    JMRIPREFIX the system prefix (M2S, or IS for an internal sensor), DECADDR the rest of the system name."""
    prefix = STAGING_SENSOR_PREFIX if system.startswith(STAGING_SENSOR_PREFIX) else LEVEL_SENSOR_PREFIX
    if not system.startswith(prefix):
        raise CatsPanelError(f"{user}: sensor {system} is neither {STAGING_SENSOR_PREFIX} nor internal")
    return occupancy_spec(prefix, system[len(prefix) :], user)


def virtual_sensor(name: str, F: Facts) -> dict[str, IoSpec] | None:
    """The IOSPECs of block `name`'s virtual occupancy sensor (the jmri_name of the device map's occupancy row that
    serves it, by that row's blocks column), or None: the middle of a double crossover's X has none (its corners do)."""
    row = F.device.occupancy.get(name)
    return None if row is None else spec(row.jmri_name, row.user_name)


def planned_sensor(name: str, F: Facts) -> dict[str, IoSpec] | None:
    """The IOSPECs of block `name`'s planned detector (its occupancy row's system_name, a draft), or None."""
    row = F.device.occupancy.get(name)
    return None if row is None or not row.system_name else spec(row.system_name, row.user_name)


def inside_os(bands: Bands, P: DeskPanel, bound_bi: int, name: str, held: Collection[str]) -> str:
    """Why device map block `name` has no block of its own on the desk, checked on the drawing: each schematic track
    it holds (`held`, its drawing keys) is drawn on main or upper from a switch to a switch (or through a turnback or a
    connector), and the plugin gave every cell of it to their OS blocks (its track key is no block, or one joined to
    an OS block). Anything else stops, naming the block."""
    found, cm = [], {}
    for bi, band, _opts in level_bands(bands, bound_bi):
        for sid, s in band["strands"].items():
            if placeholder(s) not in held:
                continue
            found.append((bi, sid))
            key = ("track", f"b{bi}:{sid}")
            if key in P.blocks and P.find(key)[0] != "os":  # union-find roots: an OS key sorts before a track key
                raise CatsPanelError(
                    f"{name}: its schematic track {s['edge']} is a desk block, but not one named {name}"
                )
            ends = [band["nodes"][e[0]] for e in (s["src"], s["dst"])]
            if not all(
                d["kind"] in ("switch", "dx") or d["kind"].startswith("turn") or d.get("sub") == "link" for d in ends
            ) or not any(d["kind"] in ("switch", "dx") for d in ends):
                raise CatsPanelError(
                    f"{name}: its schematic track {s['edge']} has no desk block and does not run "
                    "between switches, so it is not inside their OS blocks"
                )
            cm[plan_edge(s)] = s["cm"]  # as the device map measures it
    if not found or not set(held) <= {placeholder(bands[bi][1]["strands"][sid]) for bi, sid in found}:
        raise CatsPanelError(
            f"{name}: the device map's tracks {', '.join(sorted(held))} are not all drawn on main or upper"
        )
    length = round(sum(cm.values()), 1)
    return (
        f"inside its switches' OS blocks on the desk ({length:g} cm, too short at one cell per grid unit for a block)"
    )


def dark_bindings(desk: LevelDesk, stored: Mapping[str, str]) -> DarkBindings:
    """DarkBindings for the main and upper blocks: device map names, MAIN_UPPER_DISCIPLINE, the
    station plate, the virtual occupancy sensor bound (the device map's jmri_name) and the planned detector kept as
    _planned_*; the report names each device map block with no block of its own on the desk, why, and its sensor;
    `joined` the staging keys of helix blocks, bound here (helix_block, by the `stored` staging names)."""
    bands, P, F = desk.bands, desk.P, desk.F
    groups: defaultdict[BlockKey, list[BlockKey]] = defaultdict(list)
    for key in P.blocks:
        groups[P.find(key)].append(key)
    out: dict[str, BlockBinding] = {}
    log: list[str] = []
    seen: set[str] = set()
    joined: set[BlockKey] = set()
    helix = HelixNames(plan_bands.read_helix_tracks(), stored)
    part_of = dict(part_blocks(F.device).values())  # {part: its OS block}
    for root, keys in sorted(groups.items(), key=lambda kv: P.names[kv[0]]):
        panel_name = P.names[root]
        dark = [k for k in keys if level_band(bands, _band_of(k), desk.bound_bi)]
        if not dark:
            continue
        name = _dark_name(desk, DeskBlock(panel_name, keys, dark), helix, log)
        joined.update(k for k in keys if k not in dark)
        e: BlockBinding = block_entry(panel_name, name, MAIN_UPPER_DISCIPLINE)
        e.update(_dark_sensors(name, part_of.get(name, name), F))  # a part: its OS block's sensor
        if name in seen:
            log.append(f"blocks named {name} on the desk are one block")
        seen.add(name)
        out[panel_name] = e
    return DarkBindings(out, log, _unbound(desk, seen, log), joined)


def _dark_name(desk: LevelDesk, block: DeskBlock, helix: HelixNames, log: list[str]) -> str:
    """The device map block of desk block `block`: a helix track's block, which staging's keys must name too; a double
    crossover's corner or middle, the plugin's name; else device_name. CatsPanelError when the device map has no such
    block or staging names another."""
    bands, cats, F = desk.bands, desk.cats, desk.F
    panel_name, keys, dark = block
    if len(dark) < len(keys):  # a helix track: one block from staging up the helix
        name = device_name(bands, cats, dark, F, log)
        staged = {helix_block(k, helix.tracks, helix.stored) for k in keys if k not in dark}
        if staged != {name}:
            raise CatsPanelError(
                f"desk block {panel_name} holds track of staging ({', '.join(sorted(map(str, staged)))}"
                f") and of main or upper ({name}); only a helix block of "
                f"{plan_bands.HELIX_SOURCE.name} may, and both device maps must name it"
            )
        return name
    if any(k[0] in ("corner", "xmid") for k in keys):
        # a double crossover's corner or the middle of its X: the plugin named it from the corners binding
        # (level_switch_bindings), which is the device map's name
        if panel_name not in F.device.blocks and not xover_corners(panel_name, F):
            raise CatsPanelError(f"{panel_name}: no block row in {DEVICE_MAP.name}")
        return panel_name
    return device_name(bands, cats, keys, F, log)


def _dark_sensors(name: str, sensor_of: str, F: Facts) -> BlockBinding:
    """The IOSPECs of main or upper block `name`, served by the occupancy row of block `sensor_of` (its own, or a
    part's OS block): the virtual sensor bound, and the planned detector as _planned_*. From the device map alone:
    build_layout_le.py, which runs after this build in make panels, adds the sensor to the tables, and
    check_layout_facts.py checks the desk against them. CatsPanelError on a device map block with no occupancy row."""
    e: BlockBinding = {}
    bound = virtual_sensor(sensor_of, F)
    if bound:
        e.update(bound)
    elif name in F.device.blocks:
        raise CatsPanelError(f"{name}: no occupancy row in {DEVICE_MAP.name}")
    planned = planned_sensor(sensor_of, F)
    if planned:
        e.update({"_planned_" + k: v for k, v in planned.items()})
    return e


def _unbound(desk: LevelDesk, seen: Collection[str], log: list[str]) -> dict[str, Unbound]:
    """dark_bindings' report: each device map block not `seen` on the desk, why (inside_os, which stops on one that
    is not inside its switches' OS blocks), and its planned detector, logged, when it has one."""
    F = desk.F
    drawn = drawn_keys(F.device) if getattr(F.device, "path", None) else None  # None: a test's map in memory
    report: dict[str, Unbound] = {}
    for name, row in sorted(F.device.blocks.items()):
        if name in seen:
            continue
        held = drawn.keys(row.id, str(row.level)) if drawn is not None and row.id else row.trial
        why = inside_os(desk.bands, desk.P, desk.bound_bi, name, held)
        report[name] = Unbound(why=why)
        if planned_sensor(name, F):
            report[name]["detector"] = F.device.occupancy[name].user_name
            log.append(
                f"{name}: not a block of its own on the desk ({why}); its detector "
                f"{report[name]['detector']} has no block to bind"
            )
    return report


def helix_block(key: BlockKey, helix: Mapping[str, Mapping[str, str]], stored: Mapping[str, str]) -> str | None:
    """The helix block of staging desk key `key` (`helix`: {plan name: its read_helix_tracks entry}): the name store's
    name of its strand (`stored`, staging_names) is a helix track's; else None. staging_device_map.check_helix holds
    the staging device map to the same block."""
    if key[0] != "track":
        return None
    name = stored.get(key[1].split(":", 1)[1])
    return helix.get(name, {}).get("block") if name else None
